#!/usr/bin/env python3
"""Run the pinned bandit scan and fail unless every target file was scanned.

Bandit on an interpreter it does not support raises on each file, lists it under
"Files skipped", still counts its lines, reports no issues and exits 0. The exit
status alone therefore does not prove a scan, so this reads the JSON report too.

Usage (from the repository root): ``bandit_scan.py TARGET [TARGET ...]``.
Exit 0 only for a complete scan without findings; 2 for a usage or launch error;
1 for everything else.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess  # fixed argv to the pinned scanner, never a shell
import sys
import tempfile

# The only place the scanner's pins live. Bandit 1.8.6 cannot parse on 3.14.
PYTHON = "3.12"
BANDIT = "bandit[toml]@1.8.6"
COMMAND = ("uvx", "--python", PYTHON, BANDIT, "-c", "pyproject.toml")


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


def read_report(report: pathlib.Path) -> tuple[list[str], set[str]]:
    """The skipped files with their reasons, and the files bandit measured."""
    data = json.loads(report.read_text(encoding="utf-8"))
    errors = [f"{e['filename']}: {e['reason']}" for e in data["errors"]]
    return errors, {_key(name) for name in data["metrics"] if name != "_totals"}


def report_problems(report: pathlib.Path, expected: set[str]) -> list[str]:
    """What the JSON report leaves unproven about the ``expected`` files."""
    try:
        errors, metrics = read_report(report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"bandit report missing or unreadable: {exc!r}"]
    problems = [f"not scanned: {error}" for error in errors]
    problems += [
        f"absent from the report: {os.path.relpath(name)}"
        for name in sorted(expected - metrics)
    ]
    if not metrics:
        problems.append("the report lists no scanned file")
    return problems


def scan(targets: list[str], runner=subprocess.run) -> list[str]:
    """Run bandit twice (log output, then JSON report) and return the problems."""
    problems: list[str] = []
    expected: set[str] = set()
    for target in targets:
        found = expected_files(target)
        if not found:
            problems.append(f"no Python file under target: {target}")
        expected |= found
    # The human-readable findings go straight to the log.
    shown = runner([*COMMAND, "-r", *targets], check=False)
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "bandit.json"
        command = [*COMMAND, "-f", "json", "-o", str(report), "-r", *targets]
        written = runner(command, check=False, capture_output=True)
        problems += report_problems(report, expected)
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
