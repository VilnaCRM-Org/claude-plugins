#!/usr/bin/env python3
"""Verify and render a review-gate record (schema ``review-gate/v1``).

Subcommands (``--head`` is the full 40-hex head commit):

* ``check --record FILE --head SHA`` exits 0 when all six reviewers pass on SHA.
* ``render --record FILE --head SHA`` prints the Markdown verdict table, but only
  when the record passes ``check`` for that head.

The record format is closed: ``references/record-format.md`` lists every key
and every rule. The security reviewer's ``summary`` must fullmatch the
counts-only grammar ``<n> open[, <n> blocking][, <n> re-verified fixed]``
(ASCII digits).

Exit codes: 0 success, 1 gate failed (or render refused), 2 usage error,
unreadable or invalid record, or a malformed ``--head``.
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from itertools import groupby
from operator import itemgetter
from pathlib import Path

SCHEMA = "review-gate/v1"
VERDICTS = ("PASS", "PASS WITH CONDITIONS", "FAIL")
MODES = ("full", "delta")
MAX_ROUND = 5
MIN_REASON = 10
CELL_CAP = 200
SHORT_SHA = 12
MAX_LINES = 20
MAX_BYTES = 1024 * 1024
MAX_ITEMS = 100  # per JSON list or object
SHA_RE = re.compile(r"[0-9a-f]{40}")
SECURITY_SUMMARY_RE = re.compile(
    r"(?P<open>[0-9]+) open(, (?P<blocking>[0-9]+) blocking)?"
    r"(, [0-9]+ re-verified fixed)?"
)
ESCAPED = set("\\`*_[]<>&!@#|~$")
DROPPED = ("Cc", "Cf", "Cs")
BLANK_LETTERS = frozenset("\u115f\u1160\u3164\uffa0\U00013441\U00013442")
ZERO_WIDTH = "\u200b"
NEEDS_TEXT = "needs at least one letter or digit"
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
FAMILY = "(fable|opus|sonnet|haiku)"
# The alias, ``claude-<family>-<version>[-<date>][[1m]]`` or the older
# ``claude-<version>-<family>-<date>``. Only the matched form captures a family.
MODEL_RE = re.compile(
    rf"{FAMILY}"
    rf"|claude-{FAMILY}-[0-9]{{1,2}}(?:-[0-9]{{1,2}})?(?:-[0-9]{{8}})?(?:\[1m\])?"
    rf"|claude-[0-9](?:-[0-9])?-{FAMILY}-(?:[0-9]{{8}}|latest)"
)
TARGET_RE = re.compile(r"PR #[1-9][0-9]*|branch (?P<branch>.+)")
SESSION_PREFIXES = ("claude-p:", "remote:", "subagent:")
# argparse messages that go on to quote an argument value: keep the fixed part.
ECHOED_VALUE_RE = re.compile(
    r"(unrecognized arguments|invalid choice|ambiguous option"
    r"|ignored explicit argument).*",
    re.DOTALL,
)

# The documented keys of each object; any other key fails.
RECORD_KEYS = frozenset("schema plugin target head_sha round reviewers".split())
REVIEWER_KEYS = frozenset(
    "role agent model model_override_reason session commit mode verdict summary "
    "evidence conditions findings reviewed_commit fr_nfr".split()
)
CONDITION_KEYS = frozenset("id text resolved evidence".split())
FINDING_TEXTS = ("location", "failure", "fix")
FINDING_KEYS = frozenset(("id", "severity", *FINDING_TEXTS))
FR_NFR_KEYS = frozenset("ready partial gap partial_decisions".split())
DECISION_TEXTS = ("id", "owner", "decision")
DECISION_KEYS = frozenset(DECISION_TEXTS)

# role id -> (expected agent name, routed model). Order is the table order.
ROUTING = {
    "fr-nfr": ("gate-fr-nfr-reviewer", "opus"),
    "code": ("gate-code-reviewer", "opus"),
    "security": ("gate-security-reviewer", "opus"),
    "performance": ("gate-performance-reviewer", "opus"),
    "architecture": ("gate-architecture-reviewer", "opus"),
    "qa-ops": ("gate-qa-ops-reviewer", "opus"),
}

RECORD_ROLE = "record"
COLUMNS = ("Reviewer", "Agent", "Model", "Session", "Commit", "Verdict", "Summary")


class GateError(Exception):
    """Raised for unreadable or structurally invalid input (exit code 2)."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        reason = ECHOED_VALUE_RE.sub(r"\1", message)
        print(f"REVIEW_GATE_ERROR: {reason}", file=sys.stderr)
        raise SystemExit(2)


def _is_mark(char: str) -> bool:
    """A letter or digit that shows: category L* or N*, not a blank letter."""
    return unicodedata.category(char)[0] in "LN" and char not in BLANK_LETTERS


def _visible(value) -> bool:
    """A str with at least one letter or digit."""
    return isinstance(value, str) and any(map(_is_mark, value))


def _unique_keys(pairs: list) -> dict:
    data: dict = {}
    for key, value in pairs:
        if key in data:
            raise GateError(f"record has a duplicate key {_label(key)}")
        data[key] = value
    return data


def _oversized(value) -> bool:
    """Any list or object, at any depth, with more than MAX_ITEMS items."""
    pending = [value]
    while pending:
        value = pending.pop()
        if isinstance(value, (dict, list)):
            if len(value) > MAX_ITEMS:
                return True
            pending += value.values() if isinstance(value, dict) else value
    return False


def _check_container(data) -> None:
    """A JSON object within the item limit, checked before any item is read."""
    if not isinstance(data, dict):
        raise GateError("record must be a JSON object")
    if _oversized(data):
        raise GateError(f"record has a list or object with more than {MAX_ITEMS} items")


def _file_name(path: str) -> str:
    """The file's name, printable only: a line break cannot split an error line."""
    return "".join(c if c.isprintable() else "?" for c in Path(path).name)


def load_record(path: str) -> dict:
    """Read the JSON record or raise GateError naming only the record file."""
    name = _file_name(path)
    try:
        with Path(path).open("rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise GateError(f"record {name} is larger than {MAX_BYTES} bytes")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
    except RecursionError as exc:
        raise GateError(f"record {name} is nested too deeply") from exc
    except OSError as exc:
        raise GateError(
            f"cannot read record {name}: {exc.strerror or type(exc).__name__}"
        ) from exc
    except ValueError as exc:
        raise GateError(f"record {name} is not valid JSON: {exc}") from exc
    _check_container(data)
    reviewers = data.get("reviewers")
    if not isinstance(reviewers, list) or not all(
        isinstance(item, dict) for item in reviewers
    ):
        raise GateError("record 'reviewers' must be a list of objects")
    return data


def _label(value) -> str:
    """An id safe to echo: well-formed exactly as written, otherwise ``?``."""
    return value if _well_formed(value) else "?"


def _family(value) -> str | None:
    """Model family (``opus``...) of an alias or full model id, else None."""
    match = MODEL_RE.fullmatch(value) if isinstance(value, str) else None
    return next(filter(None, match.groups()), None) if match else None


def _is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_sha(value) -> bool:
    return isinstance(value, str) and SHA_RE.fullmatch(value) is not None


def _override_ok(value) -> bool:
    return isinstance(value, str) and sum(map(_is_mark, value)) >= MIN_REASON


def _model_reasons(rev: dict, model: str) -> list[str]:
    reasons = []
    explained = _override_ok(rev.get("model_override_reason"))
    if "model_override_reason" in rev and not explained:
        reasons.append(f"model_override_reason needs {MIN_REASON} letters or digits")
    if not _visible(rev.get("model")):
        reasons.append(f"model {NEEDS_TEXT}")
    elif _family(rev["model"]) != model and not explained:
        reasons.append(
            f"model must be {model} (or give model_override_reason of "
            f"{MIN_REASON}+ letters or digits)"
        )
    return reasons


def _check_agent_model(rev: dict, role: str) -> list[str]:
    agent, model = ROUTING[role]
    reasons = [] if rev.get("agent") == agent else [f"agent must be {agent}"]
    return reasons + _model_reasons(rev, model)


def _mode_reasons(rev: dict) -> list[str]:
    mode = rev.get("mode")
    if mode not in MODES:
        return ["mode must be full or delta"]
    if mode == "full":
        present = "reviewed_commit" in rev
        return ["full mode takes no reviewed_commit"] if present else []
    prior = rev.get("reviewed_commit")
    if not _is_sha(prior):
        return ["delta mode needs a 40-hex reviewed_commit"]
    if prior == rev.get("commit"):
        return ["reviewed_commit must differ from commit"]
    return []


def _check_commits(rev: dict, head: str) -> list[str]:
    reasons = []
    if not _is_sha(rev.get("commit")) or rev["commit"] != head:
        reasons.append("commit must be the 40-hex head")
    return reasons + _mode_reasons(rev)


def _session_reasons(session) -> list[str]:
    if not _visible(session):
        return []
    for prefix in SESSION_PREFIXES:
        if session.startswith(prefix) and _visible(session[len(prefix) :]):
            return []
    return ["session must be claude-p:, remote: or subagent: followed by a name"]


def _line_reasons(summary) -> list[str]:
    if isinstance(summary, str) and summary.splitlines() not in ([], [summary]):
        return ["summary must be one line"]
    return []


def _check_identity(rev: dict, role: str, head: str) -> list[str]:
    reasons = _check_agent_model(rev, role) + _check_commits(rev, head)
    for key in ("session", "summary", "evidence"):
        if not _visible(rev.get(key)):
            reasons.append(f"{key} {NEEDS_TEXT}")
    reasons += _line_reasons(rev.get("summary"))
    reasons += _session_reasons(rev.get("session"))
    if role == "security" and not _security_match(rev.get("summary")):
        reasons.append("security summary must be counts only")
    return reasons


def _security_match(summary) -> re.Match | None:
    if not isinstance(summary, str):
        return None
    return SECURITY_SUMMARY_RE.fullmatch(summary)


def _number(digits: str | None) -> str:
    """Digits without leading zeros; long input is never turned into an int."""
    return (digits or "").lstrip("0") or "0"


def _pass_reasons(opened: str, rev: dict) -> list[str]:
    reasons = []
    if opened != "0":
        reasons.append(
            "summary reports open findings: "
            "verdict must be PASS WITH CONDITIONS or FAIL"
        )
    for key in ("findings", "conditions"):
        if _list_of(rev, key):
            reasons.append(f"security PASS lists no {key}")
    return reasons


def _open_item_reasons(opened: str, rev: dict) -> list[str]:
    """PASS WITH CONDITIONS: one condition per open item."""
    if opened == "0":
        return ["security PASS WITH CONDITIONS needs an open count of 1 or more"]
    reasons = []
    if opened != str(len(_list_of(rev, "conditions"))):
        reasons.append("open count must equal the number of conditions")
    findings = str(len(_list_of(rev, "findings")))
    if (len(opened), opened) < (len(findings), findings):
        reasons.append("open count is lower than the number of findings")
    return reasons


def _summary_reasons(rev: dict, verdict: str) -> list[str]:
    """Counts in the security summary that contradict a passing verdict."""
    match = _security_match(rev.get("summary"))
    if not match:
        return []
    reasons = []
    if _number(match.group("blocking")) != "0":
        reasons.append("summary reports blocking findings under a passing verdict")
    check = _pass_reasons if verdict == "PASS" else _open_item_reasons
    return reasons + check(_number(match.group("open")), rev)


def _list_of(rev: dict, key: str) -> list:
    value = rev.get(key)
    return value if isinstance(value, list) else []


def _list_reasons(block: dict, key: str, name: str) -> list[str]:
    """An optional field, when present, must be a list."""
    if key in block and not isinstance(block[key], list):
        return [f"{name} must be a list"]
    return []


def _unknown_keys(block: dict, allowed: frozenset, name: str) -> list[str]:
    return [
        f"{name} has an undocumented key {_label(key)}"
        for key in block
        if key not in allowed
    ]


def _well_formed(value) -> bool:
    return isinstance(value, str) and ID_RE.fullmatch(value) is not None


def _duplicate_ids(items: list, kind: str) -> list[str]:
    ids = Counter(
        item["id"]
        for item in items
        if isinstance(item, dict) and _well_formed(item.get("id"))
    )
    return [
        f"{kind} id {key} is used more than once" for key, n in ids.items() if n > 1
    ]


def _resolution_reasons(cond: dict, label: str) -> list[str]:
    if cond.get("resolved") is not True:
        return [f"condition {label} is unresolved"]
    if not _visible(cond.get("evidence")):
        return [f"condition {label} resolution evidence {NEEDS_TEXT}"]
    return []


def _condition_reasons(cond) -> list[str]:
    if not isinstance(cond, dict):
        return ["condition is not an object"]
    label = _label(cond.get("id"))
    reasons = _unknown_keys(cond, CONDITION_KEYS, f"condition {label}")
    if not _well_formed(cond.get("id")):
        reasons.append(f"condition {label} needs a well-formed id")
    if not _visible(cond.get("text")):
        reasons.append(f"condition {label} text {NEEDS_TEXT}")
    return reasons + _resolution_reasons(cond, label)


def _conditions_reasons(rev: dict, verdict: str) -> list[str]:
    invalid = _list_reasons(rev, "conditions", "conditions")
    if invalid:
        return invalid
    conds = _list_of(rev, "conditions")
    if verdict == "PASS WITH CONDITIONS" and not conds:
        return ["PASS WITH CONDITIONS needs at least one condition"]
    reasons = [reason for cond in conds for reason in _condition_reasons(cond)]
    return reasons + _duplicate_ids(conds, "condition")


def _severity_reasons(finding: dict, label: str) -> list[str]:
    severity = finding.get("severity")
    if severity == "non-blocking":
        return []
    if severity == "blocking":
        return [f"blocking finding {label} under a passing verdict"]
    return [f"finding {label} needs severity blocking or non-blocking"]


def _finding_reason(finding) -> list[str]:
    if not isinstance(finding, dict):
        return ["finding is not an object"]
    label = _label(finding.get("id"))
    reasons = _unknown_keys(finding, FINDING_KEYS, f"finding {label}")
    if not _well_formed(finding.get("id")):
        reasons.append(f"finding {label} needs a well-formed id")
    reasons += [
        f"finding {label} {key} {NEEDS_TEXT}"
        for key in FINDING_TEXTS
        if not _visible(finding.get(key))
    ]
    return reasons + _severity_reasons(finding, label)


def _finding_reasons(rev: dict) -> list[str]:
    findings = _list_of(rev, "findings")
    reasons = [reason for item in findings for reason in _finding_reason(item)]
    reasons += _duplicate_ids(findings, "finding")
    return _list_reasons(rev, "findings", "findings") + reasons


def _check_verdict(rev: dict, role: str = "") -> list[str]:
    verdict = rev.get("verdict")
    if verdict not in VERDICTS:
        return ["verdict must be PASS, PASS WITH CONDITIONS or FAIL"]
    if verdict == "FAIL":
        return ["verdict is FAIL"]
    reasons = _finding_reasons(rev)
    if role == "security":
        reasons += _summary_reasons(rev, verdict)
    return reasons + _conditions_reasons(rev, verdict)


def _decision_reasons(decision) -> list[str]:
    if not isinstance(decision, dict):
        return ["partial decision is not an object"]
    reasons = _unknown_keys(decision, DECISION_KEYS, "partial decision")
    if _visible(decision.get("id")) and not _well_formed(decision["id"]):
        reasons.append("partial decision ? needs a well-formed id")
    return reasons + [
        f"partial decision {key} {NEEDS_TEXT}"
        for key in DECISION_TEXTS
        if not _visible(decision.get(key))
    ]


def _ready_reasons(block: dict) -> list[str]:
    ready = block.get("ready")
    if not isinstance(ready, int) or isinstance(ready, bool) or ready < 0:
        return ["fr_nfr.ready must be a non-negative integer"]
    partial = block.get("partial")
    if ready == 0 and _is_count(partial) and partial == 0:
        return ["fr_nfr counts no requirement"]
    return []


def _check_fr_nfr(rev: dict) -> list[str]:
    block = rev.get("fr_nfr")
    if not isinstance(block, dict):
        return ["fr_nfr block is missing"]
    reasons = _unknown_keys(block, FR_NFR_KEYS, "fr_nfr")
    reasons += _list_reasons(block, "partial_decisions", "fr_nfr.partial_decisions")
    reasons += _ready_reasons(block)
    if not _is_count(block.get("gap")) or block["gap"] != 0:
        reasons.append("fr_nfr.gap must be the integer 0")
    decisions = _list_of(block, "partial_decisions")
    if not _is_count(block.get("partial")) or block["partial"] != len(decisions):
        reasons.append("fr_nfr.partial must equal the number of partial_decisions")
    for decision in decisions:
        reasons += _decision_reasons(decision)
    return reasons + _duplicate_ids(decisions, "partial decision")


def review_reasons(rev: dict, role: str, head: str) -> list[str]:
    """All failure reasons for one reviewer entry (empty list means pass)."""
    reasons = _unknown_keys(rev, REVIEWER_KEYS, "reviewer entry")
    reasons += _check_identity(rev, role, head) + _check_verdict(rev, role)
    if role == "fr-nfr":
        reasons += _check_fr_nfr(rev)
    elif "fr_nfr" in rev:
        reasons.append("fr_nfr is only allowed for the fr-nfr role")
    return reasons


def _group_by_role(reviewers: list[dict]) -> tuple[dict[str, list[dict]], list]:
    """Entries per known role, and the role values that name no known role."""
    grouped: dict[str, list[dict]] = {role: [] for role in ROUTING}
    unknown = []
    for rev in reviewers:
        role = rev.get("role")
        if isinstance(role, str) and role in ROUTING:
            grouped[role].append(rev)
        else:
            unknown.append(role)
    return grouped, unknown


def _round_reasons(value) -> list[str]:
    if _is_count(value) and 1 <= value <= MAX_ROUND:
        return []
    return [f"round must be an integer 1 to {MAX_ROUND}"]


def _target_ok(value) -> bool:
    match = TARGET_RE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        return False
    branch = match.group("branch") or ""
    return not any(c.isspace() or unicodedata.category(c)[0] == "C" for c in branch)


def _record_reasons(record: dict, head: str) -> list[str]:
    reasons = _unknown_keys(record, RECORD_KEYS, "record")
    if record.get("schema") != SCHEMA:
        reasons.append(f"schema must be {SCHEMA}")
    if not _is_sha(record.get("head_sha")) or record["head_sha"] != head:
        reasons.append("head_sha must be the 40-hex head")
    if not _visible(record.get("plugin")):
        reasons.append(f"plugin {NEEDS_TEXT}")
    if not _target_ok(record.get("target")):
        reasons.append("target must be 'PR #<n>' or 'branch <name>'")
    return reasons + _round_reasons(record.get("round"))


def _role_reasons(entries: list[dict], role: str, head: str) -> list[str]:
    if not entries:
        return ["reviewer is missing"]
    if len(entries) > 1:
        return ["reviewer appears more than once"]
    return review_reasons(entries[0], role, head)


def evaluate(record: dict, head: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ``(failures, roles_to_rerun)`` for a loaded record."""
    grouped, unknown = _group_by_role(record["reviewers"])
    reasons = _record_reasons(record, head)
    reasons += [
        f"unknown reviewer role {name}" for name in dict.fromkeys(map(_label, unknown))
    ]
    failures = [(RECORD_ROLE, reason) for reason in reasons]
    rerun: list[str] = []
    for role in ROUTING:
        reasons = _role_reasons(grouped[role], role, head)
        failures += [(role, reason) for reason in reasons]
        if reasons:
            rerun.append(role)
    return failures, rerun


def _head_arg(value: str) -> str:
    if not SHA_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("--head must be a full 40-hex commit sha")
    return value


def _capped(failures: list[tuple[str, str]]):
    """At most MAX_LINES lines per role, then one line that counts the rest."""
    for role, group in groupby(failures, key=itemgetter(0)):
        lines = list(group)
        yield from lines[:MAX_LINES]
        if len(lines) > MAX_LINES:
            yield role, f"and {len(lines) - MAX_LINES} more"


def _print_failures(failures: list[tuple[str, str]], rerun: list[str], file) -> None:
    for role, reason in _capped(failures):
        print(f"REVIEW_GATE_FAIL: {role}: {reason}", file=file)
    if rerun:
        print(f"REVIEW_GATE_RERUN: {','.join(rerun)}", file=file)


def cmd_check(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    failures, rerun = evaluate(record, args.head)
    if not failures:
        print(
            f"REVIEW_GATE: PASS ({len(ROUTING)}/{len(ROUTING)} on "
            f"{args.head[:SHORT_SHA]})"
        )
        return 0
    _print_failures(failures, rerun, sys.stdout)
    return 1


def _cell(value) -> str:
    """Escape untrusted text for a Markdown table cell, capped at CELL_CAP chars."""
    # Line breaks and tabs are Cc: keep every space until the runs are collapsed.
    kept = "".join(
        c for c in str(value) if c.isspace() or unicodedata.category(c) not in DROPPED
    )
    text = " ".join(kept.split())[:CELL_CAP]
    text = text.replace("://", ":" + ZERO_WIDTH + "//")
    text = re.sub(r"(?i)gh-(?=\d)", lambda m: m.group(0) + ZERO_WIDTH, text)
    text = re.sub(r"(?i)www\.", lambda m: m.group(0)[:3] + ZERO_WIDTH + ".", text)
    out = []
    for ch in text:
        if ch in ESCAPED:
            out.append("\\" + ch + (ZERO_WIDTH if ch in "@#" else ""))
        else:
            out.append(ch)
    return "".join(out)


def _row(role: str, rev: dict) -> str:
    cells = (
        role,
        ROUTING[role][0],
        _family(rev["model"]) or "other",
        _cell(rev["session"]),
        rev["commit"][:SHORT_SHA],
        rev["verdict"],
        _cell(rev["summary"]),
    )
    return "| " + " | ".join(cells) + " |"


def _utf8_stdout() -> None:
    """The table is UTF-8 whatever the locale says; StringIO has no encoding."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(encoding="utf-8")


def cmd_render(args: argparse.Namespace) -> int:
    record = load_record(args.record)
    failures, rerun = evaluate(record, args.head)
    if failures:
        print("REVIEW_GATE_ERROR: render refused, record fails check", file=sys.stderr)
        _print_failures(failures, rerun, sys.stderr)
        return 1
    by_role = {rev["role"]: rev for rev in record["reviewers"]}
    table = [
        "| " + " | ".join(COLUMNS) + " |",
        "| " + " | ".join("---" for _ in COLUMNS) + " |",
        *(_row(role, by_role[role]) for role in ROUTING),
    ]
    _utf8_stdout()
    print("\n".join(table))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="review_gate_check.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    for name, func, text in (
        ("check", cmd_check, "verify the gate record on a head commit"),
        ("render", cmd_render, "print the Markdown verdict table (validated)"),
    ):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--record", required=True)
        cmd.add_argument("--head", required=True, type=_head_arg)
        cmd.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GateError as exc:
        print(f"REVIEW_GATE_ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
