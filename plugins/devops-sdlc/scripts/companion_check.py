#!/usr/bin/env python3
"""Pinned companion check and the companion triage list (FR-73, FR-75, ADR-57).

A companion is another plugin that an interactive developer session may load beside
this plugin. It is declared in the profile ``companions`` list and pinned by a
40-hex commit and a tree hash. This script only reads; it never installs, fetches or
runs anything from a companion.

``companion_check.py verify --profile F --root DIR [--max-age-days N] [--now DATE]``
checks every companion of the profile against its tree at ``DIR/<name>``. The tree
hash is the SHA-256 of one text: for each allowed skill file, in sorted order of its
relative path (``skills/<skill>/...``, slash separated), the line
``<relative path>``, the line ``<SHA-256 of the file bytes>``, each ended by a
newline. Only files below ``skills/<skill>/`` of a ``skills_allow`` skill count, so a
change to any other file leaves the hash unchanged. A changed byte, an added or a
removed allowed file and a wrong ``tree_sha256`` each give a mismatch.

A companion tree that holds ``hooks``, ``bin``, ``monitors``, ``.mcp.json``,
``.lsp.json`` or a settings file at any depth, or any symbolic link, is refused
naming the path (tier T0 is Markdown only, NFR-38). So is an allowed skill entry that
is not a regular file, that lacks the ``.md`` extension or that has an execute bit; the
check looks at the name and the mode, not at the content. Every refusal prints
``UNAVAILABLE <name>: <reason>`` and records an escalation: one ``ESCALATION`` line
of JSON with the keys of the result record, also written to ``--record FILE`` as a
JSON list when that option is given. There is no fallback: an unavailable companion
stays unavailable for the session. ``--max-age-days`` warns on standard error, and
still exits 0, when ``reviewed_on`` is older than that many days at ``--now`` (the
current date when omitted).

``companion_check.py list --profile F`` prints one triage line per companion skill,
``<name>/<skill>: interactive only``; ``triage-rows`` prints the same skills as
decision guide table rows. The headless loop reads only the plugin's own files, so
no companion text ever reaches its prompt (FR-75).

Exit codes: 0 all companions verified or listed, 1 a companion is unavailable,
2 usage or input error.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = [
    "main",
    "tree_hash",
    "forbidden_paths",
    "non_markdown_files",
    "verify_companion",
]

FORBIDDEN_NAMES = frozenset(
    {
        "hooks",
        "bin",
        "monitors",
        ".mcp.json",
        ".lsp.json",
        "settings.json",
        "settings.local.json",
    }
)
SKIPPED_DIRS = frozenset({".git"})
INTERACTIVE_ONLY = "interactive only"
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
OWNER = "maintainer"
STAGE = "companion-verify"
EXIT_CONDITION = "companion unavailable"
REQUIRED = ("name", "tree_sha256", "skills_allow", "reviewed_on")


class CompanionError(ValueError):
    """A profile or option that cannot be used; maps to exit code 2."""


def _raise(error: OSError) -> None:
    """``os.walk`` error handler: an unreadable directory makes the tree unavailable."""
    raise error


def forbidden_paths(tree: Path) -> list[str]:
    """Relative paths below ``tree`` that a Markdown-only companion must not hold."""
    found: list[str] = []
    for current, dirs, files in os.walk(tree, onerror=_raise):
        dirs[:] = sorted(name for name in dirs if name not in SKIPPED_DIRS)
        for name in sorted(dirs + files):
            path = Path(current, name)
            if name.casefold() in FORBIDDEN_NAMES or path.is_symlink():
                found.append(path.relative_to(tree).as_posix())
    return sorted(set(found))


def _allowed_files(tree: Path, skills: list[str]) -> list[Path]:
    files: list[Path] = []
    for skill in skills:
        base = tree / "skills" / skill
        if not base.is_dir():
            raise FileNotFoundError(
                errno.ENOENT, "an allowed skill directory is missing", str(base)
            )
        files.extend(path for path in base.rglob("*") if not path.is_dir())
    return sorted(files, key=lambda path: path.relative_to(tree).as_posix())


def non_markdown_files(tree: Path, skills: list[str]) -> list[str]:
    """Allowed skill entries that are not a regular ``.md`` file without execute bit."""
    return [
        path.relative_to(tree).as_posix()
        for path in _allowed_files(tree, skills)
        if not path.is_file()
        or path.suffix.lower() != ".md"
        or path.stat().st_mode & 0o111
    ]


def tree_hash(tree: Path, skills: list[str]) -> str:
    """The pinned hash of the allowed skill files of ``tree``."""
    digest = hashlib.sha256()
    for path in _allowed_files(tree, skills):
        if path.is_symlink() or not path.is_file():
            raise OSError(
                errno.EINVAL, "an allowed skill entry is not a regular file", str(path)
            )
        content = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{path.relative_to(tree).as_posix()}\n{content}\n".encode())
    return digest.hexdigest()


def load_companions(profile: Path) -> list[dict[str, Any]]:
    """The ``companions`` list of a profile; ``CompanionError`` when unusable."""
    try:
        doc = miniyaml.loads(profile.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CompanionError(f"cannot read the profile: {error}") from error
    entries = doc.get("companions") if isinstance(doc, dict) else None
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise CompanionError("companions must be a list")
    for entry in entries:
        _check_entry(entry)
    return entries


def _bare_name(value: Any) -> bool:
    return (
        isinstance(value, str)
        and NAME_PATTERN.fullmatch(value) is not None
        and ".." not in value
    )


def _check_entry(entry: Any) -> None:
    if not isinstance(entry, dict):
        raise CompanionError("a companion must be a mapping")
    for key in REQUIRED:
        if key not in entry:
            raise CompanionError(f"companion lacks the key {key}")
    name, skills = entry["name"], entry["skills_allow"]
    if not _bare_name(name):
        raise CompanionError("a companion name must be a bare name")
    if not (isinstance(skills, list) and all(_bare_name(skill) for skill in skills)):
        raise CompanionError(f"{name}: skills_allow must be a list of skill names")
    if not isinstance(entry["tree_sha256"], str):
        raise CompanionError(f"{name}: tree_sha256 must be text")


def _reviewed_on(entry: dict[str, Any]) -> date:
    try:
        return date.fromisoformat(str(entry["reviewed_on"]))
    except ValueError as error:
        raise CompanionError(f"{entry['name']}: reviewed_on must be a date") from error


def verify_companion(entry: dict[str, Any], root: Path) -> str | None:
    """Why the companion is unavailable, or None when its tree matches the pin."""
    tree = root / entry["name"]
    if not tree.is_dir() or tree.is_symlink():
        return f"the companion tree {tree} is missing"
    try:
        bad = forbidden_paths(tree)
        if bad:
            return "the tree holds a path a Markdown-only companion must not hold: " + (
                ", ".join(bad)
            )
        loose = non_markdown_files(tree, entry["skills_allow"])
        if loose:
            return "an allowed skill holds an entry that is not a plain .md file: " + (
                ", ".join(loose)
            )
        if tree_hash(tree, entry["skills_allow"]) != entry["tree_sha256"]:
            return "the tree hash does not match tree_sha256"
    except OSError as error:
        return f"the companion tree cannot be read: {error.strerror}"
    return None


def _escalation(name: str, reason: str) -> dict[str, str]:
    return {
        "stage": STAGE,
        "exit_condition": EXIT_CONDITION,
        "blocking_finding": f"{name}: {reason}",
        "recommended_action": (
            "Review the companion by pull request and refresh the commit, the tree "
            "hash and reviewed_on, or remove it from the profile."
        ),
        "owner": OWNER,
    }


def _age_warnings(
    companions: list[dict[str, Any]], max_age: int, now: date
) -> list[str]:
    warnings = []
    for entry in companions:
        age = (now - _reviewed_on(entry)).days
        if age > max_age:
            warnings.append(
                f"WARNING {entry['name']}: reviewed {age} days ago, review is due"
                f" after {max_age} days"
            )
    return warnings


def _usage_now(value: str | None) -> date:
    try:
        return date.fromisoformat(value) if value else date.today()
    except ValueError as error:
        raise CompanionError("--now must be an ISO date") from error


def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        companions = load_companions(Path(args.profile))
        now = _usage_now(args.now)
        warnings = (
            _age_warnings(companions, args.max_age_days, now)
            if args.max_age_days is not None
            else []
        )
    except CompanionError as error:
        print(redact(f"ERROR: {error}"), file=sys.stderr)
        return 2
    for line in warnings:
        print(redact(line), file=sys.stderr)
    escalations = []
    for entry in companions:
        reason = verify_companion(entry, Path(args.root))
        if reason is None:
            print(f"OK {entry['name']}: pinned tree verified")
            continue
        print(redact(f"UNAVAILABLE {entry['name']}: {reason}"))
        escalations.append(_escalation(entry["name"], reason))
    return _finish(escalations, args.record)


def _finish(escalations: list[dict[str, str]], record: str | None) -> int:
    for item in escalations:
        print(redact("ESCALATION " + json.dumps(item, sort_keys=True)))
    if record is not None:
        try:
            Path(record).write_text(
                redact(json.dumps(escalations, indent=2, sort_keys=True)) + "\n",
                encoding="utf-8",
            )
        except OSError as error:
            print(redact(f"ERROR: cannot write the record: {error}"), file=sys.stderr)
            return 2
    return 1 if escalations else 0


def _skill_pairs(profile: str) -> list[tuple[str, str]]:
    return [
        (entry["name"], skill)
        for entry in load_companions(Path(profile))
        for skill in entry["skills_allow"]
    ]


def _cmd_list(args: argparse.Namespace) -> int:
    return _print_pairs(args.profile, lambda n, s: f"{n}/{s}: {INTERACTIVE_ONLY}")


def _cmd_rows(args: argparse.Namespace) -> int:
    return _print_pairs(
        args.profile,
        lambda n, s: (
            f"| {n}/{s} | {INTERACTIVE_ONLY} | EXECUTE with evidence or NOT APPLICABLE"
            " with a reason; repository rules first |"
        ),
    )


def _print_pairs(profile: str, render: Any) -> int:
    try:
        pairs = _skill_pairs(profile)
    except CompanionError as error:
        print(redact(f"ERROR: {error}"), file=sys.stderr)
        return 2
    for name, skill in pairs:
        print(render(name, skill))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pinned companion check.")
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="check each companion against its pin")
    verify.add_argument("--profile", required=True)
    verify.add_argument("--root", required=True)
    verify.add_argument("--max-age-days", type=int)
    verify.add_argument("--now")
    verify.add_argument("--record")
    verify.set_defaults(func=_cmd_verify)
    for name, func in (("list", _cmd_list), ("triage-rows", _cmd_rows)):
        sub = commands.add_parser(name, help="print the companion skills")
        sub.add_argument("--profile", required=True)
        sub.set_defaults(func=func)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
