#!/usr/bin/env python3
"""Run the pinned bandit scan and fail unless every target file was scanned.

Bandit on an interpreter it does not support raises on each file, lists it under
"Files skipped", still counts its lines, reports no issues and exits 0. A check
that raises is only logged to stderr. The exit status alone therefore does not
prove a scan, so this reads the JSON report and that run's log too. A ``.bandit``
file under a target would change the checks, so it is a problem as well.

Usage (from the repository root): ``bandit_scan.py TARGET [TARGET ...]``.
Exit 0 only for a complete scan without findings; 2 for a usage or launch error;
1 for everything else.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess  # fixed argv to the pinned scanner, never a shell
import sys
import tempfile

# The only place the scanner's pins live. Bandit 1.8.6 cannot parse on 3.14.
PYTHON = "3.12"
BANDIT = "bandit[toml]@1.8.6"
# uv ignores packages uploaded later, so dependencies resolve the same each run.
EXCLUDE_NEWER = "2026-12-20T00:00:00Z"
UVX = ("uvx", "--exclude-newer", EXCLUDE_NEWER, "--python", PYTHON)
COMMAND = (*UVX, BANDIT, "-c", "pyproject.toml")
# Bandit's log line is "[module]\tLEVEL\tmessage". A ``log_format`` key in
# [tool.bandit] would change that, so pyproject.toml must not set one.
LOGGED = re.compile(r"^\[[^\]]*\]\t(?:ERROR|CRITICAL)\t")


def _key(path: str) -> str:
    """Comparable form of a path: bandit reports some with a leading ``./``."""
    return os.path.abspath(path)


def expected_files(target: str) -> set[str]:
    """Every Python file under ``target``, which may itself be a file.

    Bandit's ``exclude_dirs`` is deliberately not applied: a target that holds
    an excluded file fails instead of silently narrowing the scan.
    """
    path = pathlib.Path(target)
    found = path.rglob("*.py") if path.is_dir() else [path]
    return {_key(str(p)) for p in found if p.suffix == ".py" and p.is_file()}


def ini_files(target: str) -> set[str]:
    """The ``.bandit`` files bandit would load: it walks each target for them."""
    walk = os.walk(target)
    return {os.path.join(root, ".bandit") for root, _, f in walk if ".bandit" in f}


def read_report(report: pathlib.Path) -> tuple[list[str], set[str]]:
    """The skipped files with their reasons, and the files bandit measured."""
    data = json.loads(report.read_text(encoding="utf-8"))
    errors = [f"{e['filename']}: {e['reason']}" for e in data["errors"]]
    return errors, {_key(name) for name in data["metrics"] if name != "_totals"}


def report_problems(report: pathlib.Path, expected: set[str]) -> tuple[bool, list]:
    """Whether the report is readable, and what it leaves unproven."""
    try:
        errors, metrics = read_report(report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return False, [f"bandit report missing or unreadable: {exc!r}"]
    problems = [f"not scanned: {error}" for error in errors]
    problems += [
        f"absent from the report: {os.path.relpath(name)}"
        for name in sorted(expected - metrics)
    ]
    if not metrics:
        problems.append("the report lists no scanned file")
    return True, problems


def target_problems(targets: list[str]) -> tuple[list[str], set[str]]:
    """What is wrong before any run, and the files that must be scanned."""
    problems: list[str] = []
    expected: set[str] = set()
    for target in targets:
        found = expected_files(target)
        if not found:
            problems.append(f"no Python file under target: {target}")
        expected |= found
    problems += [
        f"remove {ini}: bandit reads it, pyproject.toml is the only config"
        for ini in sorted(set().union(*map(ini_files, targets)))
    ]
    return problems, expected


def scan(targets: list[str], runner=subprocess.run) -> list[str]:
    """Run bandit twice (log output, then JSON report) and return the problems."""
    problems, expected = target_problems(targets)
    # The human-readable findings go straight to the log.
    shown = runner([*COMMAND, "-r", *targets], check=False)
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "bandit.json"
        command = [*COMMAND, "-f", "json", "-o", str(report), "-r", *targets]
        written = runner(
            command, check=False, capture_output=True, text=True, errors="replace"
        )
        readable, unproven = report_problems(report, expected)
    problems += unproven
    log = written.stderr or ""
    problems += [f"bandit logged: {x}" for x in log.splitlines() if LOGGED.match(x)]
    # Otherwise the reason is only in the captured log.
    if not readable or (written.returncode and not shown.returncode):
        print(log, end="", file=sys.stderr)
    status = shown.returncode or written.returncode
    if status:
        problems.append(f"bandit exited {status} (findings or a failed run)")
    return problems


def main(argv: list[str] | None = None) -> int:
    targets = sys.argv[1:] if argv is None else argv
    if not targets or any(t.startswith("-") for t in targets):
        print("usage: bandit_scan.py TARGET [TARGET ...]", file=sys.stderr)
        return 2
    sys.stdout.flush()
    try:
        problems = scan(targets)
    except OSError as exc:
        print(f"bandit_scan: could not run uvx: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"bandit_scan: {problem}", file=sys.stderr)
    if problems:
        return 1
    count = len(set().union(*map(expected_files, targets)))
    print(f"bandit_scan: all {count} Python files scanned, no findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
