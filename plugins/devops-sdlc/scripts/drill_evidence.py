#!/usr/bin/env python3
"""Drill-evidence reader and the gate row DE (FR-66, ADR-52).

The recorded restore and failure drills run in CI of the platform repository. This
script only reads what they left behind; it never starts a drill, and no form of it
sends anything but a read request.

``drill_evidence.py fetch --repo R --profile F --out DIR --allow-network [--branch B]``
finds, for every artifact named in the profile block ``drills.<name>.records``, the
newest unexpired artifact of that name that a CI run of the trusted branch ``B``
(default ``main``) of the repository itself produced, with ``gh api`` GET requests
only (an artifact of a pull request, a fork or another branch is ignored), and
unpacks it with ``zipfile`` into ``DIR/<artifact>/``, the contained output path. An
unsafe zip entry (``..``, an absolute path, a symbolic link) unpacks nothing and
exits 1. A drill artifact that does not exist prints
``not run (drill evidence missing)``.

``drill_evidence.py check PROFILE RECORDS_DIR CLUSTER NOW PHASE COMPONENTS`` decides
row DE from the unpacked records. The arguments are positional because the
allowlist admits ``check`` without flags. ``NOW`` is the head commit date, never the
wall clock (NFR-31); ``PHASE`` is the catalog phase of the change (P0 to P4);
``COMPONENTS`` is a comma separated list of the catalog ids that the change touches.
Each drill whose ``components`` meet that list is checked once per record whose
``required_from`` phase has begun. A record passes when it is a ``pass`` for the
named cluster and component and its ``finished_at`` is at most ``max_age_days`` before
``NOW``. A missing, stale or foreign record gives ``not run (drill evidence
missing)``; a fresh ``fail`` record gives ``failed``; a record with a missing or
malformed field exits 1 naming the field. When no touched component needs a drill the
row is ``not run (not applicable)``.

Exit codes: 0 pass or not applicable, 1 missing, stale, failed or malformed evidence
or an unsafe artifact, 2 usage, input or ``gh`` error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import stat
import sys
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hosting_scope  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402
from gh_comments import GhError  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = ["check", "fetch", "main"]

Runner = Callable[[list[str]], bytes]

MISSING = "not run (drill evidence missing)"
NOT_APPLICABLE = "not run (not applicable)"
FAILED = "failed"
PASSED = "pass"
PHASES = ("P0", "P1", "P2", "P3", "P4")
RECORD_FIELDS = (
    "drill",
    "component",
    "cluster",
    "started_at",
    "finished_at",
    "result",
    "rto_seconds",
    "rpo_seconds",
)
TEXT_FIELDS = ("drill", "component", "cluster")
TIME_FIELDS = ("started_at", "finished_at")
NUMBER_FIELDS = ("rto_seconds", "rpo_seconds")
RESULTS = ("pass", "fail")
SECONDS_PER_DAY = 86400
_ARTIFACT = re.compile(r"[A-Za-z0-9._-]+")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_BRANCH = re.compile(r"[A-Za-z0-9_./-]+")


class RecordError(Exception):
    """A drill record that does not match the schema; names the field."""


class Verdict:
    """The outcome of one required record."""

    def __init__(self, drill: str, artifact: str, outcome: str) -> None:
        self.drill = drill
        self.artifact = artifact
        self.outcome = outcome

    def line(self) -> str:
        return f"DE {self.drill} [{self.artifact}]: {self.outcome}"


def _number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_time(value: Any, field: str) -> datetime:
    """Parse an ISO 8601 timestamp, taking a zone-less one as UTC."""
    try:
        text = str(value)
        if text[-1:] in ("Z", "z"):
            # datetime.fromisoformat takes a Z suffix only from Python 3.11.
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError as error:
        raise RecordError(f"{field}: not an ISO 8601 timestamp") from error
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _field_problem(record: dict[str, Any], field: str) -> str | None:
    value = record[field]
    if field in TEXT_FIELDS and not (isinstance(value, str) and value.strip()):
        return "must be a non-empty string"
    if field == "result" and value not in RESULTS:
        return f"must be one of {list(RESULTS)}"
    if field in NUMBER_FIELDS and not _number(value):
        return "must be a non-negative integer"
    return None


def validate_record(record: Any) -> dict[str, Any]:
    """Return the record when it is sound; raise ``RecordError`` naming the field."""
    if not isinstance(record, dict):
        raise RecordError("record: must be a JSON object")
    for field in RECORD_FIELDS:
        if field not in record:
            raise RecordError(f"{field}: missing")
        problem = _field_problem(record, field)
        if problem is not None:
            raise RecordError(f"{field}: {problem}")
        if field in TIME_FIELDS:
            parse_time(record[field], field)
    if parse_time(record["started_at"], "started_at") > parse_time(
        record["finished_at"], "finished_at"
    ):
        raise RecordError("started_at: is after finished_at")
    return record


def load_drills(profile: Path) -> dict[str, Any]:
    """The ``drills`` mapping of a profile; ``ValueError`` when unusable."""
    doc = miniyaml.loads(profile.read_text(encoding="utf-8"))
    drills = doc.get("drills") if isinstance(doc, dict) else None
    if not isinstance(drills, dict) or not drills:
        raise ValueError("the profile has no drills block")
    findings: list[validate_profile.Finding] = []
    validate_profile._check_drills(drills, findings)
    if findings:
        path, reason = findings[0]
        raise ValueError(f"the drills block is invalid: {path}: {reason}")
    return drills


def _record_problem(record: Any) -> str | None:
    """Why a profile record is unusable, or None when it is sound."""
    if not isinstance(record, dict):
        return "a record must be a mapping"
    artifact = record.get("artifact")
    age = record.get("max_age_days")
    if not (isinstance(artifact, str) and _ARTIFACT.fullmatch(artifact)):
        return "artifact must be a bare name"
    if ".." in artifact:
        return "artifact must be a bare name"
    if not (isinstance(age, int) and not isinstance(age, bool) and age > 0):
        return "max_age_days must be positive"
    if record.get("required_from") not in PHASES:
        return "required_from must be a phase"
    return None


def _records_of(name: str, entry: Any) -> list[dict[str, Any]]:
    records = entry.get("records") if isinstance(entry, dict) else None
    if not isinstance(records, list) or not records:
        raise ValueError(f"drills.{name}.records must be a non-empty list")
    for record in records:
        problem = _record_problem(record)
        if problem is not None:
            raise ValueError(f"drills.{name}: {problem}")
    return records


def _components_of(name: str, entry: Any) -> list[str]:
    components = entry.get("components") if isinstance(entry, dict) else None
    if not isinstance(components, list) or not all(
        isinstance(item, str) for item in components
    ):
        raise ValueError(f"drills.{name}.components must be a list of catalog ids")
    return components


def _trusted_run(item: dict[str, Any], branch: str) -> bool:
    """True when the artifact came from a run of ``branch`` of this repository."""
    run = item.get("workflow_run")
    if not isinstance(run, dict) or run.get("head_branch") != branch:
        return False
    source, head = run.get("repository_id"), run.get("head_repository_id")
    return source is not None and source == head


def find_newest(artifacts: list[Any], key: str, branch: str = "main") -> int | None:
    """Id of the newest unexpired artifact named ``key`` of a trusted run."""
    ids = [
        item["id"]
        for item in artifacts
        if isinstance(item, dict)
        and item.get("name") == key
        and not item.get("expired")
        and isinstance(item.get("id"), int)
        and _trusted_run(item, branch)
    ]
    return max(ids) if ids else None


def _newest_id(runner: Runner, repo: str, key: str, branch: str = "main") -> int | None:
    for page in range(1, hosting_scope.MAX_PAGES + 1):
        listed = hosting_scope.listing(runner, repo, key, page)
        found = find_newest(listed, key, branch)
        if found is not None or len(listed) < hosting_scope.PAGE_SIZE:
            return found
    return None


def _artifact_names(drills: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for name, entry in drills.items():
        for record in _records_of(name, entry):
            if record["artifact"] not in names:
                names.append(record["artifact"])
    return names


def _refuse_links(data: bytes) -> None:
    """Refuse a zip that holds a member marked as a symbolic link."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            if stat.S_ISLNK(info.external_attr >> 16):
                raise hosting_scope.UnsafeZipError(
                    f"unsafe zip entry {info.filename!r}: a symbolic link"
                )


def _symlinked_part(out: Path) -> Path | None:
    """The first symbolic link on the path of ``out``, itself or an ancestor.

    When ``out`` sits inside the working directory only the parts below it are checked,
    so a link above the checkout (a temporary directory that is a link on some systems)
    does not refuse a safe path. When ``out`` is outside the working directory, every
    part up to the root is checked, the safer choice because nothing vouches for the
    directories above it.
    """
    path = Path(os.path.abspath(out))
    cwd = Path(os.path.abspath(Path.cwd()))
    parts = (path, *path.parents)
    if path != cwd and cwd in path.parents:
        parts = parts[: parts.index(cwd)]
    return next((part for part in parts if part.is_symlink()), None)


def _check_fetch_args(repo: str, branch: str, out: Path) -> None:
    if not _REPO.fullmatch(repo) or ".." in repo.split("/"):
        raise ValueError(f"repository must look like owner/name, got {repo!r}")
    if not _BRANCH.fullmatch(branch) or ".." in branch:
        raise ValueError(f"--branch must be a plain branch name, got {branch!r}")
    linked = _symlinked_part(out)
    if linked is not None:
        raise ValueError(
            f"--out must not be or sit below a symbolic link, got {str(out)!r}"
            f" ({str(linked)!r})"
        )
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"--out must be a new or empty directory, got {str(out)!r}")


def fetch(
    repo: str,
    drills: dict[str, Any],
    out: Path,
    runner: Runner | None = None,
    branch: str = "main",
) -> tuple[list[str], list[str]]:
    """Download and unpack each drill artifact; GET requests only.

    Returns the unpacked and the missing artifact names.
    """
    _check_fetch_args(repo, branch, out)
    gh = runner or hosting_scope.default_runner
    fetched: list[str] = []
    missing: list[str] = []
    for key in _artifact_names(drills):
        artifact_id = _newest_id(gh, repo, key, branch)
        if artifact_id is None:
            missing.append(key)
            continue
        data = gh(
            [
                "api",
                "--method",
                "GET",
                f"repos/{repo}/actions/artifacts/{artifact_id}/zip",
            ]
        )
        _refuse_links(data)
        hosting_scope.unpack(data, out / key)
        fetched.append(key)
    return fetched, missing


def load_record(
    directory: Path,
    drill: str,
    cluster: str | None = None,
    components: list[str] | None = None,
) -> dict[str, Any] | None:
    """The newest valid record of ``drill`` below ``directory``; None when absent.

    Records of another cluster, or of a component outside ``components`` when
    that list is given, are skipped before the newest is chosen, so a newer
    record for another cluster cannot hide a fresh one. Every ``*.json`` file
    below the directory is read as a record, so a file that does not match the
    schema raises ``RecordError``; keep other JSON out of the artifact.
    """
    if not directory.is_dir():
        return None
    found: list[tuple[datetime, dict[str, Any]]] = []
    for path in sorted(directory.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise RecordError(f"{path.name}: not valid JSON") from error
        record = validate_record(data)
        if record["drill"] != drill:
            continue
        if cluster is not None and record["cluster"] != cluster:
            continue
        if components and record["component"] not in components:
            continue
        found.append((parse_time(record["finished_at"], "finished_at"), record))
    return max(found, key=lambda pair: pair[0])[1] if found else None


def _judge(
    record: dict[str, Any] | None,
    now: datetime,
    max_age_days: int,
) -> str:
    if record is None:
        return MISSING
    finished = parse_time(record["finished_at"], "finished_at")
    # A record newer than NOW (a weekly drill finished after the head commit)
    # counts as fresh, age 0; the clock is an argument, so the verdict is stable.
    if (now - finished).total_seconds() > max_age_days * SECONDS_PER_DAY:
        return MISSING
    return PASSED if record["result"] == "pass" else FAILED


def check(
    drills: dict[str, Any],
    records_dir: Path,
    cluster: str,
    now: datetime,
    phase: str,
    touched: list[str],
) -> list[Verdict]:
    """Decide row DE: one verdict per required record of each needed drill."""
    verdicts: list[Verdict] = []
    for name, entry in drills.items():
        components = _components_of(name, entry)
        if not set(components) & set(touched):
            continue
        for record in _records_of(name, entry):
            if PHASES.index(record["required_from"]) > PHASES.index(phase):
                continue
            artifact = record["artifact"]
            needed = [item for item in components if item in touched]
            found = load_record(records_dir / artifact, name, cluster, needed)
            outcome = _judge(found, now, record["max_age_days"])
            verdicts.append(Verdict(name, artifact, outcome))
    return verdicts


def _usage_time(value: str) -> datetime:
    """Parse the NOW argument; a bad one is a usage error, not a bad record."""
    try:
        return parse_time(value, "NOW")
    except RecordError as error:
        raise ValueError(str(error)) from error


def _cmd_check(args: argparse.Namespace) -> int:
    try:
        if args.phase not in PHASES:
            raise ValueError(f"PHASE must be one of {list(PHASES)}")
        now = _usage_time(args.now)
        touched = [item for item in args.components.split(",") if item]
        drills = load_drills(Path(args.profile))
        verdicts = check(
            drills, Path(args.records), args.cluster, now, args.phase, touched
        )
    except RecordError as error:
        print(redact(f"ERROR: bad drill record: {error}"), file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(redact(f"ERROR: cannot check drill evidence: {error}"), file=sys.stderr)
        return 2
    if not verdicts:
        print(f"DE: {NOT_APPLICABLE}")
        return 0
    for verdict in verdicts:
        print(verdict.line())
    return 0 if all(item.outcome == PASSED for item in verdicts) else 1


def _cmd_fetch(args: argparse.Namespace) -> int:
    if not args.allow_network:
        print("ERROR: fetch needs --allow-network", file=sys.stderr)
        return 2
    try:
        fetched, missing = fetch(
            args.repo,
            load_drills(Path(args.profile)),
            Path(args.out),
            branch=args.branch,
        )
    except (hosting_scope.UnsafeZipError, zipfile.BadZipFile) as error:
        print(redact(f"ERROR: unusable drill artifact: {error}"), file=sys.stderr)
        return 1
    except (OSError, ValueError, GhError) as error:
        print(redact(f"ERROR: cannot fetch drill records: {error}"), file=sys.stderr)
        return 2
    for key in missing:
        print(f"{key}: {MISSING}")
    print(f"OK: unpacked {len(fetched)} drill artifact(s) into {args.out}")
    return 1 if missing else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Drill evidence reader, row DE.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_cmd = commands.add_parser("fetch", help="download drill artifacts")
    fetch_cmd.add_argument("--repo", required=True)
    fetch_cmd.add_argument("--profile", required=True)
    fetch_cmd.add_argument("--out", required=True)
    fetch_cmd.add_argument("--branch", default="main")
    fetch_cmd.add_argument("--allow-network", action="store_true")
    fetch_cmd.set_defaults(func=_cmd_fetch)
    check_cmd = commands.add_parser("check", help="decide row DE")
    for name in ("profile", "records", "cluster", "now", "phase", "components"):
        check_cmd.add_argument(name)
    check_cmd.set_defaults(func=_cmd_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
