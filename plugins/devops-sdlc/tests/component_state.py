#!/usr/bin/env python3
"""Measure the prompt components of the plugin against the 0.1.0 base ref.

The retained suites pin the 0.1.0 totals and contract strings. While the plan adds
skills and agents, rewrites commands and retires components, they read the 0.1.0 set
from the base ref and a declared manifest instead (ADR-37). This module is test
support and stays on the standard library.
"""

from __future__ import annotations

import argparse
import importlib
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
# Prompt-corpus ceilings per release point (ADR-38, ADR-42): the measured 0.1.0 corpus,
# that corpus plus ten skills, the peak of Epics 5 and 6 (the 600,000-byte cap of
# ADR-38 minus an 8,000-byte request allowance; the loader cap is the ADR-46
# 890,000-byte MAX_CONTEXT of agent_cli) and the final corpus after the seven
# retirements.
BASE_CORPUS = 326_104
ADDITIVE_CORPUS = 460_000
PEAK_CORPUS = 592_000
FINAL_CORPUS = 530_000
SCRIPTS = PLUGIN / "scripts"
TESTS = Path(__file__).resolve().parent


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


def base_or_current(
    path: str,
    root: Path = PLUGIN,
    base: str | None = None,
    manifest: Mapping[str, list[dict]] | None = None,
) -> str:
    """Return the text a path-specific assertion reads (ADR-37).

    The working-tree text while the file is identical to the base ref or is a declared
    addition; the blob at the base ref once it is rewritten or retired. A path that is
    neither in the base set nor in the manifest fails closed, naming the path.
    """
    ref = base or resolve_base(root)
    old = base_files(root, ref)
    data = manifest or load_manifest()
    if path not in old and path not in {e["path"] for e in data["additions"]}:
        raise ComponentStateError(
            f"Component is neither in the base set nor in the manifest: {path}"
        )
    if path in old and tree_files(root).get(path) != old[path]:
        return git(root, "show", f"{ref}:./{path}")
    file = root / path
    if not file.is_file():
        raise ComponentStateError(
            f"Declared component is missing from the tree: {path}"
        )
    return file.read_text(encoding="utf-8")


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


def load_module(name: str, folder: Path):
    """Import a retained module of the plugin; the isolated mode has no script path."""
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    return importlib.import_module(name)


def corpus_ceiling(
    epic: int,
    root: Path = PLUGIN,
    manifest: Mapping[str, list[dict]] | None = None,
) -> int:
    """The corpus ceiling of a release point (ADR-38, ADR-42)."""
    check_epic(epic)
    if epic > 4:
        return FINAL_CORPUS if epic == 7 else PEAK_CORPUS
    data = manifest or load_manifest()
    if any(e["epic"] == 4 and (root / e["path"]).is_file() for e in data["additions"]):
        return ADDITIVE_CORPUS
    return BASE_CORPUS


def corpus_check(
    epic: int,
    root: Path = PLUGIN,
    manifest: Mapping[str, list[dict]] | None = None,
) -> tuple[str, list[str]]:
    """Measure the corpus that the agent CLI loads; return the line and problems."""
    adapter = load_module("agent_cli", SCRIPTS)
    ceiling = corpus_ceiling(epic, root, manifest)
    fallback = (
        "; ADR-38 records per-session component selection as the fallback, "
        "which needs a new ADR and story before the cap is raised"
    )
    try:
        context, loaded = adapter.read_plugin_components(root)
    except adapter.AdapterError as error:
        return "", [f"CORPUS: loader failed, ceiling {ceiling}: {error}{fallback}"]
    size = len(context.encode("utf-8"))
    line = (
        f"CORPUS: {size} bytes over {len(loaded)} components, "
        f"ceiling {ceiling}, headroom {ceiling - size}"
    )
    if size > ceiling:
        return "", [f"{line}, over the ceiling{fallback}"]
    return line, []


def snapshot_check(root: Path = PLUGIN) -> tuple[str, list[str]]:
    """Measure the plugin snapshot of the prompt judge against its bounds (ADR-40)."""
    judge = load_module("prompt_judge", TESTS)
    sizes = [
        path.stat().st_size
        for path in root.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and not judge.SKIPPED_DIRECTORIES.intersection(path.relative_to(root).parts)
    ]
    limits = f"limits {judge.MAX_SNAPSHOT_BYTES} and {judge.MAX_FILES}"
    line = (
        f"SNAPSHOT: {sum(sizes)} bytes in {len(sizes)} files, {limits}, "
        f"headroom {judge.MAX_SNAPSHOT_BYTES - sum(sizes)}"
    )
    try:
        judge.plugin_snapshot(root)
    except judge.AssessmentError as error:
        return "", [f"{line}: {error}"]
    return line, []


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
        corpus_line, corpus_found = corpus_check(args.epic, root)
        snapshot_line, snapshot_found = snapshot_check(root)
        found += corpus_found + snapshot_found
    except ComponentStateError as error:
        print(error, file=sys.stderr)
        return 1
    for line in found:
        print(line, file=sys.stderr)
    if found:
        return 1
    print(f"OK epic {args.epic}: {count} required components present")
    print(corpus_line)
    print(snapshot_line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
