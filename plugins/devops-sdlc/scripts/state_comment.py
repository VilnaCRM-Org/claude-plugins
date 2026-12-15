#!/usr/bin/env python3
"""Issue state comment: a mirror of the local ledger, edited in place.

The local ledger file ``target/do-sdlc/ledger/<N>-<slug>.json`` is the counter
authority; ``sync`` mirrors it into one issue comment that starts with the
marker below (FR-4). The ledger input is a JSON object::

    {"schema_version": 1, "issue": 31,
     "counters": {"issue": 1, "plan": 1, "implement": 2, "review": 0, "qa": 0,
                  "finish-pr": {"A": 0, "B": 0, "C": 0, "W": 0, "R": 0, "P": 0}},
     "stages": [{"stage": "issue", "state": "PASSED", "head_sha": "3f2a9c1",
                 "iteration": 1, "at": "2026-12-01T09:12:44Z"}],
     "scale": {"scale": "enterprise", "reason": "...",
               "signals": {"S1": 2, "S2": true, "S3": "additive", "S4": false,
                           "S5": false, "S6": true, "S7": 640}}}

Ledger states ``PASSED`` and ``SKIPPED`` map to ``PASS`` (a skip adds a degrade
note), ``IN_PROGRESS`` stays, ``BLOCKED`` and ``FAILED`` map to ``ESCALATED``.
Every body is redacted before it is posted or cached (NFR-4); posting needs
the explicit network flag (NFR-13); when ``gh`` is unreachable ``resume`` uses
the cache copy and says so (NFR-6, NFR-18).

Callers pass ``--cache target/do-sdlc/state/<N>-<slug>.json`` to both ``sync``
and ``resume``; there is no default path. The cache is written only after the
post succeeds. The ledger input above is the mirror schema that the ledger
writer (stories 5.x and 6.x) must produce.

Exit codes: 0 success, 1 failure, 2 usage or posting refused, 3 conflict.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gh_comments as gh  # noqa: E402
from redaction import redact  # noqa: E402

MARKER = "<!-- do-sdlc-state -->"
STAGES = ("issue", "plan", "implement", "review", "qa", "finish-pr")
EXACT_HEAD_STAGES = ("review", "qa")
LIVE_STAGE = "finish-pr"
FINISH_KEYS = "ABCWRP"
RESULT_MAP = {
    "PASSED": "PASS",
    "SKIPPED": "PASS",
    "IN_PROGRESS": "IN_PROGRESS",
    "BLOCKED": "ESCALATED",
    "FAILED": "ESCALATED",
}
OUTWARD = ("PASS", "IN_PROGRESS", "ESCALATED")
SCALES = ("quick-flow", "bmad-method", "enterprise")
CONTRACTS = ("none", "additive", "breaking")
BOOLEAN_SIGNALS = ("S2", "S4", "S5", "S6")
COLUMNS = ("stage", "result", "head_sha", "iteration", "at")
HEADER = "| stage | result | head_sha | iteration | at |"
SEPARATOR = "| --- | --- | --- | --- | --- |"
FIELDS = (
    "COUNTERS",
    "DONE_STAGE",
    "RESUME_STAGE",
    "BLOCKED_STAGE",
    "GATE1",
    "SCALE",
)
_SHA = re.compile(r"[0-9a-f]{7,40}")
_AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_FINISH = re.compile(r"A(\d+)\.B(\d+)\.C(\d+)\.W(\d+)\.R(\d+)\.P(\d+)")
_SIGNALS = re.compile(
    r"S1=(\d+) S2=(true|false) S3=(none|additive|breaking) S4=(true|false) "
    r"S5=(true|false) S6=(true|false) S7=(\d+)"
)
Ancestor = Callable[[str, str], bool]


class StateError(ValueError):
    """The ledger, the comment or the git state is not usable."""


def _count(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise StateError(f"{name} must be a non-negative integer")
    return value


def _counters(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) - set(STAGES):
        raise StateError("counters must be an object keyed by stage")
    out: dict[str, Any] = {
        name: _count(raw.get(name, 0), f"counter {name}") for name in STAGES[:-1]
    }
    finish = raw.get(LIVE_STAGE, {})
    if not isinstance(finish, dict) or set(finish) - set(FINISH_KEYS):
        raise StateError("finish-pr counters must be an object keyed A B C W R P")
    out[LIVE_STAGE] = {
        key: _count(finish.get(key, 0), f"counter finish-pr {key}")
        for key in FINISH_KEYS
    }
    return out


def _record(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise StateError("a stage record must be an object")
    stage, state = raw.get("stage"), raw.get("state")
    head, stamp = raw.get("head_sha"), raw.get("at")
    if stage not in STAGES or state not in RESULT_MAP:
        raise StateError(f"unknown stage or state in record {raw!r}")
    if not isinstance(head, str) or not _SHA.fullmatch(head):
        raise StateError(f"stage {stage}: head_sha must be 7 to 40 lowercase hex")
    if not isinstance(stamp, str) or not _AT.fullmatch(stamp):
        raise StateError(f"stage {stage}: at must be an ISO UTC timestamp")
    iteration = _count(raw.get("iteration"), f"stage {stage} iteration")
    return {
        "stage": stage,
        "state": state,
        "head_sha": head,
        "iteration": iteration,
        "at": stamp,
    }


def _signals(signals: Any) -> dict[str, Any]:
    keys = {f"S{n}" for n in range(1, 8)}
    if not isinstance(signals, dict) or set(signals) != keys:
        raise StateError("scale signals must be S1 to S7")
    if signals["S3"] not in CONTRACTS:
        raise StateError("signal S3 must be none, additive or breaking")
    if any(type(signals[key]) is not bool for key in BOOLEAN_SIGNALS):
        raise StateError("signals S2, S4, S5 and S6 must be booleans")
    _count(signals["S1"], "signal S1")
    _count(signals["S7"], "signal S7")
    return signals


def _scale(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("scale") not in SCALES:
        raise StateError("scale must be an object naming a known scale")
    reason = raw.get("reason")
    if not isinstance(reason, str) or not reason.strip() or "\n" in reason:
        raise StateError("scale reason must be one non-empty line")
    return {
        "scale": raw["scale"],
        "reason": reason.strip(),
        "signals": _signals(raw.get("signals")),
    }


def load_ledger(path: Path) -> dict[str, Any]:
    """Read and validate a ledger file."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise StateError(f"ledger {path} is unreadable: {error}") from error
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise StateError("ledger must be an object with schema_version 1")
    issue = _count(raw.get("issue"), "issue")
    records = raw.get("stages")
    if not isinstance(records, list):
        raise StateError("ledger stages must be a list")
    stages = [_record(item) for item in records]
    if len({item["stage"] for item in stages}) != len(stages):
        raise StateError("ledger holds two records for one stage")
    return {
        "issue": issue,
        "counters": _counters(raw.get("counters", {})),
        "stages": stages,
        "scale": _scale(raw.get("scale")),
    }


def counters_line(counters: dict[str, Any]) -> str:
    """Return the ``COUNTERS:`` line of a normalized counter set."""
    plain = ",".join(f"{name}={counters[name]}" for name in STAGES[:-1])
    finish = ".".join(f"{key}{counters[LIVE_STAGE][key]}" for key in FINISH_KEYS)
    return f"COUNTERS: {plain},{LIVE_STAGE}={finish}"


def _scale_line(scale: dict[str, Any] | None) -> str:
    if scale is None:
        return "SCALE: pending"
    sig = scale["signals"]
    flag = {key: str(sig[key]).lower() for key in BOOLEAN_SIGNALS}
    text = (
        f"S1={sig['S1']} S2={flag['S2']} S3={sig['S3']} S4={flag['S4']} "
        f"S5={flag['S5']} S6={flag['S6']} S7={sig['S7']}"
    )
    return f"SCALE: {scale['scale']} | {text} | {scale['reason']}"


def _derive(rows: list[dict[str, Any]]) -> tuple[str, str, str]:
    by_stage = {row["stage"]: row for row in rows}
    passed = [row for row in rows if row["result"] == "PASS"]
    done = "none"
    if passed:
        last = passed[-1]
        done = f"{last['stage']} {last['head_sha']} {last['iteration']}"
    blocked = next((r["stage"] for r in rows if r["result"] == "ESCALATED"), "none")
    pending = (n for n in STAGES if by_stage.get(n, {}).get("result") != "PASS")
    return done, next(pending, "none"), blocked


def render(
    ledger: dict[str, Any], gate1_login: str | None = None
) -> tuple[str, list[str]]:
    """Return the redacted comment body and the degrade notes."""
    if gate1_login is not None and not _LOGIN.fullmatch(gate1_login):
        raise StateError(f"not a GitHub login: {gate1_login!r}")
    by_stage = {item["stage"]: item for item in ledger["stages"]}
    rows, notes = [], []
    for name in STAGES:
        if name not in by_stage:
            continue
        item = by_stage[name]
        if item["state"] == "SKIPPED":
            notes.append(f"stage {name} was SKIPPED and is shown as PASS")
        rows.append({**item, "result": RESULT_MAP[item["state"]]})
    done, resume, blocked = _derive(rows)
    table = ["| " + " | ".join(str(r[key]) for key in COLUMNS) + " |" for r in rows]
    gate = "pending" if gate1_login is None else f"approved by {gate1_login}"
    lines = [
        MARKER,
        HEADER,
        SEPARATOR,
        *table,
        counters_line(ledger["counters"]),
        f"DONE_STAGE: {done}",
        f"RESUME_STAGE: {resume}",
        f"BLOCKED_STAGE: {blocked}",
        f"GATE1: {gate}",
        _scale_line(ledger["scale"]),
    ]
    return redact("\n".join(lines)) + "\n", notes


def _row(line: str) -> dict[str, Any]:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    if len(cells) != 5:
        raise StateError(f"table row needs five columns: {line!r}")
    stage, result, head, iteration, stamp = cells
    if (
        stage not in STAGES
        or result not in OUTWARD
        or not _SHA.fullmatch(head)
        or not iteration.isdecimal()
        or not _AT.fullmatch(stamp)
    ):
        raise StateError(f"invalid table row: {line!r}")
    return {
        "stage": stage,
        "result": result,
        "head_sha": head,
        "iteration": int(iteration),
        "at": stamp,
    }


def _parse_counters(text: str) -> dict[str, Any]:
    *plain, finish = text.split(",")
    values = dict(item.partition("=")[::2] for item in plain)
    name, _, tail = finish.partition("=")
    match = _FINISH.fullmatch(tail)
    if (
        name != LIVE_STAGE
        or match is None
        or list(values) != list(STAGES[:-1])
        or not all(value.isdecimal() for value in values.values())
    ):
        raise StateError(f"invalid COUNTERS line: {text!r}")
    # isdecimal() and the \d of _FINISH admit exactly what int() accepts.
    out: dict[str, Any] = {key: int(value) for key, value in values.items()}
    finish_values = map(int, match.groups())
    out[LIVE_STAGE] = dict(zip(FINISH_KEYS, finish_values, strict=True))
    return out


def _parse_gate(text: str) -> str | None:
    if text == "pending":
        return None
    login = text.removeprefix("approved by ")
    if login == text or not _LOGIN.fullmatch(login):
        raise StateError(f"invalid GATE1 line: {text!r}")
    return login


def _parse_scale(text: str) -> dict[str, Any] | None:
    if text == "pending":
        return None
    name, _, rest = text.partition(" | ")
    signals, _, reason = rest.partition(" | ")
    match = _SIGNALS.fullmatch(signals)
    if name not in SCALES or match is None or not reason:
        raise StateError(f"invalid SCALE line: {text!r}")
    s1, s2, s3, s4, s5, s6, s7 = match.groups()
    return {
        "scale": name,
        "reason": reason,
        "signals": {
            "S1": int(s1),
            "S2": s2 == "true",
            "S3": s3,
            "S4": s4 == "true",
            "S5": s5 == "true",
            "S6": s6 == "true",
            "S7": int(s7),
        },
    }


def _stage_field(text: str, allow_detail: bool) -> str:
    stage = text.split(" ")[0]
    if stage != "none" and stage not in STAGES or (not allow_detail and " " in text):
        raise StateError(f"invalid stage field: {text!r}")
    return text


def _fields(lines: list[str]) -> dict[str, str]:
    found = {}
    for line in lines:
        key, _, value = line.partition(": ")
        if key in FIELDS:
            found[key] = value
    if set(found) != set(FIELDS):
        raise StateError("a state field line is missing")
    return found


def parse(body: str) -> dict[str, Any]:
    """Parse a state comment body into the fields it mirrors."""
    lines = body.splitlines()
    if len(lines) < 3 or lines[0].strip() != MARKER:
        raise StateError("the body does not start with the state marker")
    if lines[1].strip() != HEADER or lines[2].strip() != SEPARATOR:
        raise StateError("the stage table header is missing")
    fields = _fields(lines[3:])
    return {
        "stages": [_row(line) for line in lines[3:] if line.startswith("|")],
        "counters": _parse_counters(fields["COUNTERS"]),
        "done_stage": _stage_field(fields["DONE_STAGE"], True),
        "resume_stage": _stage_field(fields["RESUME_STAGE"], False),
        "blocked_stage": _stage_field(fields["BLOCKED_STAGE"], False),
        "gate1": _parse_gate(fields["GATE1"]),
        "scale": _parse_scale(fields["SCALE"]),
    }


def _same_head(recorded: str, head: str) -> bool:
    return recorded.startswith(head) or head.startswith(recorded)


def _check(
    name: str, record: dict[str, Any] | None, head: str, ancestor: Ancestor
) -> tuple[bool, str]:
    if record is None:
        return False, "no record"
    if record["result"] != "PASS":
        return False, f"result is {record['result']}"
    if name == LIVE_STAGE:
        return False, "re-derived live from the PR, CI and status"
    if name in EXACT_HEAD_STAGES:
        if _same_head(record["head_sha"], head):
            return True, "head equals HEAD"
        return False, "head differs from HEAD"
    if ancestor(record["head_sha"], head):
        return True, "head is an ancestor of HEAD"
    return False, "head is not an ancestor of HEAD"


def validate(
    parsed: dict[str, Any] | None, head: str, ancestor: Ancestor
) -> dict[str, Any]:
    """Judge each stage record against HEAD and name the stage to resume at."""
    if not _SHA.fullmatch(head):
        raise StateError(f"HEAD must be 7 to 40 lowercase hex, got {head!r}")
    by_stage = {r["stage"]: r for r in parsed["stages"]} if parsed else {}
    stages, first_invalid = [], None
    for name in STAGES:
        valid, reason = _check(name, by_stage.get(name), head, ancestor)
        if first_invalid is not None:
            valid, reason = False, f"re-run because stage {first_invalid} is invalid"
        elif not valid:
            first_invalid = name
        stages.append({"stage": name, "valid": valid, "reason": reason})
    return {"resume_stage": first_invalid or "none", "stages": stages}


def read_state(
    repo: str, issue: int, runner: gh.Runner, cache: Path | None
) -> tuple[dict[str, Any] | None, str, list[str]]:
    """Return the parsed comment, where it came from and the degrade notes."""
    try:
        found = gh.find(repo, issue, MARKER, gh.current_login(runner), runner)
    except gh.GhError as error:
        if cache is None or not cache.is_file():
            raise StateError(f"gh is unreachable and no cache copy exists: {error}")
        note = f"gh unreachable, the cache copy {cache} was used: {error}"
        return parse(_read_cache(cache, issue)), "cache", [note]
    if found is None:
        return None, "none", []
    return parse(found["body"]), "comment", []


def _read_cache(cache: Path, issue: int) -> str:
    """Return the body of the cache copy of ``issue``; any other copy is refused."""
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        body = data["body"]
        copy_issue = data["issue"]
        version = data["schema_version"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise StateError(f"cache copy {cache} is unreadable: {error}") from error
    if type(version) is not int or version != 1 or not isinstance(body, str):
        raise StateError(f"cache copy {cache} is not a state cache copy")
    if type(copy_issue) is not int or copy_issue != issue:
        raise StateError(f"cache copy {cache} is for issue {copy_issue}, not {issue}")
    return body


def _write_cache(cache: Path, issue: int, body: str) -> None:
    cache.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"schema_version": 1, "issue": issue, "body": body})
    handle, temp = tempfile.mkstemp(dir=cache.parent, prefix=".state-")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(payload)
    os.replace(temp, cache)


def seed_ledger(parsed: dict[str, Any], issue: int, path: Path) -> bool:
    """Create a ledger from a parsed comment; never replace an existing one.

    The create is exclusive, so a ledger a concurrent stage made after the
    first check is left untouched; on the no-hard-link path it is exclusive only
    against other seeders (the lock).
    """
    if path.exists():
        return False
    back = {"PASS": "PASSED", "ESCALATED": "FAILED", "IN_PROGRESS": "IN_PROGRESS"}
    stages = [{**row, "state": back[row["result"]]} for row in parsed["stages"]]
    for row in stages:
        del row["result"]
    ledger = {
        "schema_version": 1,
        "issue": issue,
        "stages": stages,
        "counters": parsed["counters"],
        "scale": parsed["scale"],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    return _create_exclusive(path, json.dumps(ledger, indent=2) + "\n")


def _create_exclusive(path: Path, text: str) -> bool:
    """Write ``text`` to ``path`` only when no file exists there; report whether it did.

    A hard link of a finished temp file is the exclusive create, so no reader
    sees a half-written ledger. On a filesystem without hard links the link
    fails with another error and a lock-guarded rename takes its place.
    """
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".ledger-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        try:
            os.link(temp, path)
        except FileExistsError:
            return False
        except OSError:
            return _create_without_link(path, text)
    finally:
        os.unlink(temp)
    return True


def _create_without_link(path: Path, text: str) -> bool:
    """Create the ledger where hard links are refused, without a visible partial file.

    An exclusive lock file beside the ledger serialises the creators; the text is
    written to a private temp file and moved over the final name in one rename, so a
    reader sees either no ledger or the whole one. Whatever fails removes the lock and
    the temp file, so a later run is not blocked. A process killed while it holds the
    lock leaves it behind: a later run then raises ``StateError`` until it is removed.
    """
    lock = path.with_name(path.name + ".lock")
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        if path.exists():
            return False
        raise StateError(
            f"ledger lock {lock} is held or stale; "
            "remove it once no other run is active"
        ) from None
    stage = None
    try:
        if path.exists():
            return False
        handle, stage = tempfile.mkstemp(dir=path.parent, prefix=".ledger-")
        try:
            stream = os.fdopen(handle, "w", encoding="utf-8")
        except BaseException:
            os.close(handle)
            raise
        with stream:
            stream.write(text)
        os.replace(stage, path)
        stage = None
    finally:
        if stage is not None:
            with contextlib.suppress(OSError):
                os.unlink(stage)
        with contextlib.suppress(OSError):
            os.unlink(lock)
    return True


def _merge_counters(
    ledger: dict[str, Any], posted: dict[str, Any] | None, notes: list[str]
) -> None:
    """Never lower a counter the comment already shows (counters are not reset)."""
    if posted is None:
        return
    mine = ledger["counters"]
    for name in STAGES[:-1]:
        if mine[name] < posted["counters"][name]:
            notes.append(f"counter {name} kept at {posted['counters'][name]}")
            mine[name] = posted["counters"][name]
    for key in FINISH_KEYS:
        old = posted["counters"][LIVE_STAGE][key]
        if mine[LIVE_STAGE][key] < old:
            notes.append(f"counter finish-pr {key} kept at {old}")
            mine[LIVE_STAGE][key] = old


def _require_network(allow_network: bool, action: str) -> None:
    """Refuse (exit 2) a GitHub round trip that was not opted into (NFR-13)."""
    if not allow_network:
        raise gh.NetworkRefusedError(f"{action} requires --allow-network")


def sync(
    ledger: dict[str, Any],
    repo: str,
    *,
    gate1_login: str | None,
    allow_network: bool,
    cache: Path | None,
    runner: gh.Runner,
) -> dict[str, Any]:
    """Mirror the ledger into the one state comment and refresh the cache copy."""
    _require_network(allow_network, "syncing the state comment")
    issue = ledger["issue"]
    existing = gh.find(repo, issue, MARKER, gh.current_login(runner), runner)
    notes: list[str] = []
    posted = None
    if existing is not None:
        try:
            posted = parse(existing["body"])
        except StateError as error:
            notes.append(
                f"the posted state comment was unreadable and is replaced: {error}"
            )
    _merge_counters(ledger, posted, notes)
    body, render_notes = render(ledger, gate1_login)
    stored = gh.upsert(
        repo,
        issue,
        MARKER,
        gh.current_login(runner),
        body,
        expected_updated_at=existing["updated_at"] if existing else None,
        allow_network=True,
        runner=runner,
    )
    if cache is not None:
        _write_cache(cache, issue, stored["body"])
    return {
        "comment_id": stored["id"],
        "created": stored["created"],
        "updated_at": stored["updated_at"],
        "degrade_notes": [*notes, *render_notes],
    }


def _git(args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=gh.DEFAULT_TIMEOUT,
        )  # nosec B603 B607
    except (OSError, subprocess.TimeoutExpired) as error:
        raise StateError(f"git could not run: {error}") from error


def git_is_ancestor(sha: str, head: str) -> bool:
    """Run ``git merge-base --is-ancestor``; exit 1 means not an ancestor.

    A commit that does not exist locally (rewritten history, a fresh clone)
    is not an ancestor, so the stage is invalid and is re-run (FR-4, NFR-6).
    """
    known = _git(["cat-file", "-e", f"{sha}^{{commit}}"])
    if known.returncode != 0:
        return False
    result = _git(["merge-base", "--is-ancestor", sha, head])
    if result.returncode not in (0, 1):
        raise StateError(f"git merge-base failed: {result.stderr.strip()}")
    return result.returncode == 0


def git_head() -> str:
    """Return the full SHA of HEAD."""
    result = _git(["rev-parse", "HEAD"])
    if result.returncode != 0:
        raise StateError(f"git rev-parse failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Issue state comment mirror.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("render", "sync"):
        item = sub.add_parser(name)
        item.add_argument("--ledger", required=True, type=Path)
        item.add_argument("--gate1-approved-by", dest="gate1")
    sub.choices["sync"].add_argument("--repo", required=True)
    sub.choices["sync"].add_argument("--allow-network", action="store_true")
    sub.choices["sync"].add_argument("--cache", type=Path)
    sub.add_parser("parse").add_argument("file", help="comment body file, - for stdin")
    resume = sub.add_parser("resume")
    resume.add_argument("--repo", required=True)
    resume.add_argument("--issue", required=True, type=int)
    resume.add_argument("--head")
    resume.add_argument("--cache", type=Path)
    resume.add_argument("--allow-network", action="store_true")
    resume.add_argument(
        "--seed-ledger",
        type=Path,
        help="write the ledger from the state comment when this file is absent",
    )
    return parser


def _notes(notes: list[str]) -> None:
    for note in notes:
        print(f"degrade: {note}", file=sys.stderr)


def _dispatch(
    args: argparse.Namespace, runner: gh.Runner, ancestor: Ancestor
) -> dict[str, Any] | str:
    if args.command == "parse":
        text = (
            sys.stdin.read() if args.file == "-" else Path(args.file).read_text("utf-8")
        )
        return parse(text)
    if args.command == "resume":
        _require_network(args.allow_network, "reading the state comment")
        parsed, source, notes = read_state(args.repo, args.issue, runner, args.cache)
        verdict = validate(parsed, args.head or git_head(), ancestor)
        _notes(notes)
        seeded = False
        if parsed is not None and args.seed_ledger is not None:
            seeded = seed_ledger(parsed, args.issue, args.seed_ledger)
        return {
            "source": source,
            **verdict,
            "ledger_seeded": seeded,
            "degrade_notes": notes,
        }
    ledger = load_ledger(args.ledger)
    if args.command == "render":
        body, notes = render(ledger, args.gate1)
        _notes(notes)
        return body
    result = sync(
        ledger,
        args.repo,
        gate1_login=args.gate1,
        allow_network=args.allow_network,
        cache=args.cache,
        runner=runner,
    )
    _notes(result["degrade_notes"])
    return result


def main(
    argv: list[str] | None = None,
    runner: gh.Runner = gh.default_runner,
    ancestor: Ancestor = git_is_ancestor,
) -> int:
    """Run the CLI; map conflicts to 3, refusals to 2 and other failures to 1."""
    args = _parser().parse_args(argv)
    try:
        output = _dispatch(args, runner, ancestor)
    except gh.ConflictError as error:
        print(f"state_comment: conflict: {error}", file=sys.stderr)
        return gh.EXIT_CONFLICT
    except gh.NetworkRefusedError as error:
        print(f"state_comment: {error}", file=sys.stderr)
        return gh.EXIT_REFUSED
    except (StateError, gh.GhError, OSError) as error:
        print(f"state_comment: {error}", file=sys.stderr)
        return 1
    if isinstance(output, str):
        sys.stdout.write(output)
    else:
        print(json.dumps(output, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
