#!/usr/bin/env python3
"""Measure the prompt components of the plugin against the 0.1.0 base ref.

The retained suites pin the 0.1.0 totals and contract strings. While the plan adds
skills and agents, rewrites commands and retires components, they read the 0.1.0 set
from the base ref and a declared manifest instead (ADR-37). This module is test
support and stays on the standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).resolve().parent / "component_manifest.json"
BASE_TAG = "devops-sdlc-v0.1.0"
BASE_COMMIT = "41858fd"
BASE_ENV = "RELEASE_BASE"
GROUPS = ("commands", "agents", "skills")
SKIPPED = {"__pycache__"}
# Release-point order of the epics: Epic 8 is additive and lands before 5 to 7 (ADR-42).
RANK = {1: 1, 2: 2, 3: 3, 4: 4, 8: 5, 5: 6, 6: 7, 7: 8}
ADDITIVE = (1, 2, 3, 4, 8)
UNCHANGED, REWRITTEN, ADDED, RETIRED = "unchanged", "rewritten", "added", "retired"


class ComponentStateError(Exception):
    """The component state cannot be measured, so every caller fails closed."""


def git(root: Path, *args: str, data: str | None = None) -> str:
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            input=data,
            capture_output=True,
            text=True,
            check=False,
            env=environment,
        )
    except OSError as error:
        raise ComponentStateError(f"git is not runnable: {error}") from error
    if result.returncode != 0:
        raise ComponentStateError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def resolve_base(root: Path = PLUGIN) -> str:
    """Return the first base ref that resolves; fail closed naming every ref tried."""
    candidates = [os.environ.get(BASE_ENV) or BASE_TAG, BASE_COMMIT]
    for candidate in candidates:
        try:
            git(root, "rev-parse", "--verify", "--quiet", candidate + "^{commit}")
        except ComponentStateError:
            continue
        return candidate
    raise ComponentStateError(
        "Release base ref not found: tried "
        + " and ".join(candidates)
        + ". The suites that read the base ref need the full history (fetch-depth: 0)."
    )


def component_of(path: str) -> str:
    """Map a file under skills/<name>/ to its SKILL.md; others map to themselves."""
    parts = path.split("/")
    if parts[0] == "skills" and len(parts) > 2:
        return f"skills/{parts[1]}/SKILL.md"
    return path


def kind_of(path: str) -> str:
    parts = path.split("/")
    if parts[0] == "commands":
        return "command"
    if parts[0] == "agents":
        return "agent"
    return "guide" if len(parts) == 2 else "skill"


def base_files(root: Path = PLUGIN, base: str | None = None) -> dict[str, str]:
    ref = base or resolve_base(root)
    listing = git(root, "ls-tree", "-r", ref, "--", *GROUPS)
    files = {}
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        files[path] = meta.split()[2]
    return files


def tree_files(root: Path = PLUGIN) -> dict[str, str]:
    paths = sorted(
        path.relative_to(root).as_posix()
        for group in GROUPS
        for path in (root / group).rglob("*")
        if path.is_file() and not SKIPPED.intersection(path.parts)
    )
    if not paths:
        return {}
    absolute = "\n".join(str(root / path) for path in paths) + "\n"
    hashes = git(root, "hash-object", "--no-filters", "--stdin-paths", data=absolute)
    return dict(zip(paths, hashes.split(), strict=True))


def classify(root: Path = PLUGIN, base: str | None = None) -> dict[str, str]:
    """Classify every file under commands, agents and skills by blob comparison."""
    old, new = base_files(root, base), tree_files(root)
    states = {}
    for path in sorted(set(old) | set(new)):
        if path not in new:
            states[path] = RETIRED
        elif path not in old:
            states[path] = ADDED
        else:
            states[path] = UNCHANGED if old[path] == new[path] else REWRITTEN
    return states


def components(paths: Iterable[str]) -> list[str]:
    return sorted({component_of(path) for path in paths})


def base_set(root: Path = PLUGIN, base: str | None = None) -> dict[str, list[str]]:
    """The 0.1.0 components by kind, read from the base ref."""
    grouped: dict[str, list[str]] = {
        "command": [],
        "agent": [],
        "skill": [],
        "guide": [],
    }
    for path in components(base_files(root, base)):
        grouped[kind_of(path)].append(path)
    return grouped


def load_manifest(path: Path | None = None) -> dict[str, list[dict]]:
    data = json.loads((path or MANIFEST).read_text(encoding="utf-8"))
    seen: set[str] = set()
    for key in ("additions", "retiring"):
        for entry in data[key]:
            if entry["epic"] not in RANK:
                raise ComponentStateError(
                    f"Manifest epic {entry['epic']} is unknown: {entry['path']}"
                )
            if entry["path"] in seen:
                raise ComponentStateError(
                    f"Manifest declares a component twice: {entry['path']}"
                )
            seen.add(entry["path"])
    return data


def check_epic(epic: int) -> int:
    if epic not in range(1, 8):
        raise ValueError(f"epic must be 1 to 7, not {epic}")
    return epic


def required(
    epic: int,
    root: Path = PLUGIN,
    base: str | None = None,
    manifest: Mapping[str, list[dict]] | None = None,
) -> list[str]:
    """Base components still required plus manifest additions up to that epic."""
    check_epic(epic)
    data = manifest or load_manifest()
    retiring = {e["path"] for e in data["retiring"] if RANK[e["epic"]] <= RANK[epic]}
    needed = set(components(base_files(root, base))) - retiring
    needed |= {e["path"] for e in data["additions"] if RANK[e["epic"]] <= RANK[epic]}
    return sorted(needed)


def undeclared(
    root: Path = PLUGIN,
    base: str | None = None,
    manifest: Mapping[str, list[dict]] | None = None,
) -> list[str]:
    """Components in the tree that are neither in the base set nor in the manifest."""
    data = manifest or load_manifest()
    declared = {e["path"] for e in data["additions"]}
    added = [p for p, s in classify(root, base).items() if s == ADDED]
    return sorted({c for c in components(added) if c not in declared})


def too_early(entry: dict, epic: int) -> bool:
    """An addition is on disk too early when its epic ranks above the release point."""
    if epic <= 4:
        return entry["epic"] not in ADDITIVE
    return RANK[entry["epic"]] > RANK[epic]


def problems(
    epic: int,
    root: Path = PLUGIN,
    base: str | None = None,
    manifest: Mapping[str, list[dict]] | None = None,
) -> list[str]:
    data = manifest or load_manifest()
    ref = base or resolve_base(root)
    states = classify(root, ref)
    on_disk = {p for p, s in states.items() if s != RETIRED}
    found = [
        f"missing required component: {p}"
        for p in required(epic, root, ref, data)
        if p not in on_disk
    ]
    found += [f"undeclared component: {p}" for p in undeclared(root, ref, data)]
    for entry in data["additions"]:
        if entry["path"] in on_disk and too_early(entry, epic):
            found.append(
                f"component of epic {entry['epic']} on disk at epic {epic}: "
                + entry["path"]
            )
    for entry in data["retiring"]:
        if RANK[entry["epic"]] <= RANK[epic] and entry["path"] in on_disk:
            found.append(f"retired component still present: {entry['path']}")
    if epic <= 4:
        found += [
            f"rewritten base component: {p}"
            for p, s in states.items()
            if s == REWRITTEN
        ]
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check", help="verify the component state of a release point"
    )
    check.add_argument("--epic", type=int, required=True, choices=range(1, 8))
    check.add_argument("--root", type=Path, default=PLUGIN)
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        found = problems(args.epic, root)
        count = len(required(args.epic, root))
    except ComponentStateError as error:
        print(error, file=sys.stderr)
        return 1
    for line in found:
        print(line, file=sys.stderr)
    if found:
        return 1
    print(f"OK epic {args.epic}: {count} required components present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
