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
import math
import os
import re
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
# Epic 9 is the shared review gate of 0.3.0 (one skill, six agents, one command):
# additive like Epic 8, so it ranks beside it and may be on disk at every release point.
# Epic 10 adds the operations skills learned from the first platform launch, likewise.
RANK = {1: 1, 2: 2, 3: 3, 4: 4, 8: 5, 9: 5, 10: 5, 5: 6, 6: 7, 7: 8}
ADDITIVE = (1, 2, 3, 4, 8, 9, 10)
UNCHANGED, REWRITTEN, ADDED, RETIRED = "unchanged", "rewritten", "added", "retired"
# Prompt-corpus ceilings per release point (ADR-38, ADR-42, ADR-46): the measured 0.1.0
# corpus, that corpus plus ten skills, the additive line once any Epic 8 deliverable is
# on disk (the 0.2.0 value plus E = 286,000), the peak of Epics 5 and 6 and the final
# corpus after the seven retirements. The loader cap is the 890,000-byte MAX_CONTEXT of
# agent_cli (the peak plus an 8,000-byte request allowance, rounded up).
BASE_CORPUS = 326_104
ADDITIVE_CORPUS = 460_000
EPIC8_CORPUS = 746_000
PEAK_CORPUS = 878_000
FINAL_CORPUS = 816_000
# The per-session budget of ADR-46 Statement 2: 60 percent of the assumed window at the
# conservative 3.0 bytes per token, and the byte-per-token rates that the report prints.
EXPLICIT_CONTEXT_TOKENS = 300_000
SESSION_BUDGET = 540_000
BYTES_PER_TOKEN = (5.1, 4.0, 3.0)
# Per-file bound of an extended Epic 4 skill before the Epic 8 lift (ADR-48).
BASE_SKILL_BOUND = 12_500
# Fixture economy of the Epic 8 stored fixtures (NFR-29).
MAX_FIXTURE_FILES = 120
MAX_FIXTURE_BYTES = 600_000
# What the landing story of Epic 8 finds on disk (Story 8.53, FR-72, NFR-22).
LANDING_SKILLS = {
    "total": 38,
    "retained": 14,
    "epic4": 10,
    "epic8": 11,
    "epic9": 1,
    "epic10": 2,
}
LANDING_DELIVERABLES = {"script": 10, "test": 14}
LANDING_COMPONENTS = 37
SECTION_HEAD = re.compile(r"^### (C-[0-9]{2})\b", re.M)
CATALOG = PLUGIN / "contract" / "component-catalog.yml"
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
    additions = {entry["path"] for entry in data["additions"]}
    for entry in data.get("deliverables", []):
        if entry["epic"] != 8 or entry["path"] in seen:
            raise ComponentStateError(
                f"Manifest deliverable is not unique or not of epic 8: {entry['path']}"
            )
        seen.add(entry["path"])
    for path in data.get("bounds", {}):
        if path not in additions:
            raise ComponentStateError(f"Manifest bound for an undeclared skill: {path}")
    return data


def check_epic(epic: int) -> int:
    if epic not in range(1, 9):
        raise ValueError(f"epic must be 1 to 8, not {epic}")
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
    declared |= set(components(base_files(root, base)))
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
    if epic in ADDITIVE:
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
    """The corpus ceiling of a release point (ADR-38, ADR-42, ADR-46)."""
    check_epic(epic)
    if epic in (5, 6):
        return PEAK_CORPUS
    if epic == 7:
        return FINAL_CORPUS
    data = manifest or load_manifest()
    if epic8_lifted(root, data):
        return EPIC8_CORPUS
    if any(e["epic"] == 4 and (root / e["path"]).is_file() for e in data["additions"]):
        return ADDITIVE_CORPUS
    return BASE_CORPUS


def epic8_lifted(root: Path, manifest: Mapping[str, list[dict]]) -> bool:
    """True once any Epic 8 deliverable of the manifest is on disk (ADR-46)."""
    return any(
        (root / entry["path"]).is_file() for entry in manifest.get("deliverables", [])
    )


def bound_of(path: str, root: Path, manifest: Mapping[str, list[dict]]) -> int | None:
    """The per-file bound of a skill file, or None when the manifest sets none."""
    bound = manifest.get("bounds", {}).get(path)
    if bound is None:
        return None
    entry = next(e for e in manifest["additions"] if e["path"] == path)
    if entry["epic"] == 4 and not epic8_lifted(root, manifest):
        return BASE_SKILL_BOUND
    return bound


def skill_sizes(root: Path) -> dict[str, int]:
    """The byte size of every skill file that sits at skills/<name>/SKILL.md."""
    return {
        path.relative_to(root).as_posix(): path.stat().st_size
        for path in sorted((root / "skills").glob("*/SKILL.md"))
        if path.is_file()
    }


def bound_problems(root: Path, manifest: Mapping[str, list[dict]]) -> list[str]:
    """Name every skill file that is larger than its per-file bound (ADR-48)."""
    found = []
    for path, size in skill_sizes(root).items():
        bound = bound_of(path, root, manifest)
        if bound is not None and size > bound:
            name = path.split("/")[1]
            found.append(
                f"skill {name}: {size} bytes is over its bound of {bound} bytes "
                f"by {size - bound} (ADR-48)"
            )
    return found


def fixture_counts(root: Path, manifest: Mapping[str, list[dict]]) -> tuple[int, int]:
    """Files and bytes of the stored Epic 8 fixtures named by the manifest globs."""
    files = {
        path
        for pattern in manifest.get("fixture_globs", [])
        for path in root.glob(pattern)
        if path.is_file()
    }
    return len(files), sum(path.stat().st_size for path in files)


def fixture_check(
    root: Path, manifest: Mapping[str, list[dict]]
) -> tuple[str, list[str]]:
    count, size = fixture_counts(root, manifest)
    line = (
        f"FIXTURES: {size} bytes in {count} files, "
        f"limits {MAX_FIXTURE_BYTES} and {MAX_FIXTURE_FILES}"
    )
    if count > MAX_FIXTURE_FILES or size > MAX_FIXTURE_BYTES:
        return line, [f"{line}, over the fixture economy rule (NFR-29)"]
    return line, []


def token_line(size: int) -> str:
    """The tokens of a byte count at each rate, from the typical to the conservative."""
    parts = [
        f"{math.ceil(size / rate)} at {rate} bytes per token"
        for rate in BYTES_PER_TOKEN
    ]
    return "TOKENS: " + ", ".join(parts)


def corpus_check(
    epic: int,
    root: Path = PLUGIN,
    manifest: Mapping[str, list[dict]] | None = None,
) -> tuple[str, list[str]]:
    """Measure the corpus that the agent CLI loads; return the line and problems."""
    _, line, found = measure_corpus(epic, root, manifest)
    return ("" if found else line), found


def measure_corpus(
    epic: int,
    root: Path = PLUGIN,
    manifest: Mapping[str, list[dict]] | None = None,
) -> tuple[int, str, list[str]]:
    """Read the whole corpus on the judge-snapshot path; return size, line, problems."""
    adapter = load_module("agent_cli", SCRIPTS)
    ceiling = corpus_ceiling(epic, root, manifest)
    fallback = (
        "; ADR-38 records per-session component selection as the fallback, "
        "which needs a new ADR and story before the cap is raised"
    )
    try:
        context, loaded = adapter.read_plugin_components(root, None, True)
    except adapter.AdapterError as error:
        message = f"CORPUS: loader failed, ceiling {ceiling}: {error}{fallback}"
        return 0, "", [message]
    size = len(context.encode("utf-8"))
    line = (
        f"CORPUS: {size} bytes over {len(loaded)} components, "
        f"ceiling {ceiling}, headroom {ceiling - size}"
    )
    if size > ceiling:
        return size, line, [f"{line}, over the ceiling (ADR-46){fallback}"]
    return size, line, []


def snapshot_check(root: Path = PLUGIN) -> tuple[str, list[str]]:
    """Measure the plugin snapshot of the prompt judge against its bounds (ADR-40)."""
    judge = load_module("prompt_judge", TESTS)
    sizes = [
        path.stat().st_size
        for path in root.rglob("*")
        if path.is_file()
        and not path.is_symlink()
        and not judge.outside_snapshot(path.relative_to(root))
    ]
    limits = f"limits {judge.MAX_SNAPSHOT_BYTES} and {judge.MAX_FILES}"
    line = (
        f"SNAPSHOT: {sum(sizes)} bytes in {len(sizes)} files, {limits}, "
        f"headroom {judge.MAX_SNAPSHOT_BYTES - sum(sizes)}"
    )
    try:
        judge.plugin_snapshot(root)
    except judge.AssessmentError as error:
        return line, [f"{line}: {error}"]
    return line, []


def composed_bytes(root: Path, selection: object, prompt: str) -> int:
    """Bytes of the request a session composes: selected chunks plus the prompt.

    The chunks come from ``agent_cli.component_chunk``, the helper the loader uses, so
    the two counts cannot drift apart. This does not call ``read_plugin_components``:
    a selection and the judge snapshot exclude each other, and the loader refuses
    above the session ceiling before it could report a byte count.
    """
    adapter = load_module("agent_cli", SCRIPTS)
    total = len(prompt.encode("utf-8"))
    for path in adapter.selected_component_paths(root, selection):
        body = adapter.read_bounded(path, adapter.MAX_CONTEXT)
        if re.search(r"!\s*`", body):  # the loader's rule in read_plugin_components
            raise adapter.AdapterError(
                "Evaluation cannot load dynamic shell prompt expansion."
            )
        total += len(adapter.component_chunk(root, path, body).encode("utf-8"))
    return total


def budget_report(role: str, size: int) -> list[str]:
    """The lines of the budget report: bytes, tokens at each rate, window share."""
    shares = ", ".join(
        f"{100 * size / rate / EXPLICIT_CONTEXT_TOKENS:.1f} percent at {rate}"
        for rate in BYTES_PER_TOKEN
    )
    return [
        f"BUDGET {role}: {size} bytes composed, ceiling {SESSION_BUDGET}, "
        f"headroom {SESSION_BUDGET - size}",
        token_line(size),
        f"WINDOW: share of {EXPLICIT_CONTEXT_TOKENS} tokens {shares}",
    ]


def budget_main(args: argparse.Namespace) -> int:
    """Measure one session against the per-session ceiling (ADR-46); 2 on usage."""
    adapter = load_module("agent_cli", SCRIPTS)
    try:
        selection = json.loads(adapter.read_bounded(args.selection))
        prompt = adapter.read_bounded(args.prompt_file) if args.prompt_file else ""
        size = composed_bytes(args.root.resolve(), selection, prompt)
    except (OSError, ValueError, adapter.AdapterError) as error:
        print(f"usage: {error}", file=sys.stderr)
        return 2
    for line in budget_report(args.role, size):
        print(line)
    if size > SESSION_BUDGET:
        print(
            f"BUDGET {args.role}: {size} bytes is over the per-session ceiling of "
            f"{SESSION_BUDGET} bytes (ADR-46); split the selection",
            file=sys.stderr,
        )
        return 1
    return 0


def landing_skill_problems(root: Path, manifest: Mapping[str, list[dict]]) -> list[str]:
    """Count the skill folders: retained, Epic 4 and Epic 8 (Story 8.53)."""
    names = {path.split("/")[1] for path in skill_sizes(root)}
    added = {
        epic: {
            e["path"].split("/")[1]
            for e in manifest["additions"]
            if e["epic"] == epic and e["path"].startswith("skills/")
        }
        for epic in (4, 8, 9, 10)
    }
    counts = {
        "total": len(names),
        "retained": len(names - added[4] - added[8] - added[9] - added[10]),
        "epic4": len(names & added[4]),
        "epic8": len(names & added[8]),
        "epic9": len(names & added[9]),
        "epic10": len(names & added[10]),
    }
    # A retiring skill that is gone (Story 7.1) leaves both the total and the retained
    # count; the count is all or none because the retired set is removed together.
    retiring = {
        e["path"].split("/")[1]
        for e in manifest["retiring"]
        if e["path"].startswith("skills/")
    }
    gone = retiring - names
    expected = dict(LANDING_SKILLS)
    expected["total"] -= len(gone)
    expected["retained"] -= len(gone)
    found = []
    if gone and gone != retiring:
        found.append(
            "landing: the retiring skills leave together, but only "
            f"{', '.join(sorted(gone))} are gone"
        )
    return found + [
        f"landing: {counts[key]} skill folders counted for {key}, expected {want}"
        for key, want in expected.items()
        if counts[key] != want
    ]


def landing_deliverable_problems(
    root: Path, manifest: Mapping[str, list[dict]]
) -> list[str]:
    """The ten Epic 8 scripts and the fourteen Epic 8 test modules are on disk."""
    found = []
    for kind, want in LANDING_DELIVERABLES.items():
        paths = [e["path"] for e in manifest["deliverables"] if e["kind"] == kind]
        found += [
            f"landing: missing Epic 8 {kind}: {path}"
            for path in paths
            if not (root / path).is_file()
        ]
        if len(paths) != want:
            found.append(
                f"landing: the manifest declares {len(paths)} Epic 8 {kind} "
                f"files, expected {want}"
            )
    return found


def landing_coverage(root: Path) -> tuple[int, int, list[str]]:
    """Components of the catalog with exactly one section in their owning skill."""
    miniyaml = load_module("miniyaml", SCRIPTS)
    try:
        text = (root / CATALOG.relative_to(PLUGIN)).read_text(encoding="utf-8")
        entries = miniyaml.loads(text)["components"]
        pairs = [(entry["id"], entry["owning_skill"]) for entry in entries]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return 0, 0, [f"landing: the component catalog cannot be read: {error}"]
    found, covered = [], 0
    expected = {f"C-{number:02d}" for number in range(1, LANDING_COMPONENTS + 1)}
    seen: set[str] = set()
    for cid, skill in pairs:
        if not isinstance(cid, str) or not isinstance(skill, str):
            found.append(
                f"landing: a catalog entry has a malformed id or owner: {cid!r}"
            )
            continue
        if cid in seen:
            found.append(f"landing: {cid} is listed more than once in the catalog")
            continue
        seen.add(cid)
        if cid not in expected:
            found.append(f"landing: {cid} is not a component of the catalog range")
            continue
        try:
            body = (root / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            found.append(f"landing: {cid} has no owning skill file {skill}")
            continue
        sections = SECTION_HEAD.findall(body).count(cid)
        if sections == 1:
            covered += 1
        else:
            found.append(f"landing: {cid} has {sections} sections in {skill}")
    return covered, len(pairs), found


def landing_present(root: Path, manifest: Mapping[str, list[dict]]) -> dict[str, int]:
    """How many declared Epic 8 scripts and test modules exist on disk."""
    return {
        kind: sum(
            (root / entry["path"]).is_file()
            for entry in manifest["deliverables"]
            if entry["kind"] == kind
        )
        for kind in LANDING_DELIVERABLES
    }


def landing_report(
    root: Path, manifest: Mapping[str, list[dict]]
) -> tuple[str, list[str]]:
    """The LANDING line of check --epic 8 and its problems (Story 8.53)."""
    covered, total, found = landing_coverage(root)
    if total != LANDING_COMPONENTS:
        found.append(
            f"landing: the catalog lists {total} components, expected "
            f"{LANDING_COMPONENTS}"
        )
    found += landing_skill_problems(root, manifest)
    found += landing_deliverable_problems(root, manifest)
    names = {path.split("/")[1] for path in skill_sizes(root)}
    present = landing_present(root, manifest)
    line = (
        f"LANDING: {len(names)} skill folders, {covered} of {total} components "
        f"covered, {present['script']} scripts and "
        f"{present['test']} test modules of Epic 8"
    )
    return line, found


def epic8_report(
    root: Path, manifest: Mapping[str, list[dict]], size: int
) -> tuple[list[str], list[str]]:
    """The extra lines of check --epic 8 and its fixture-economy problems."""
    bounds = manifest.get("bounds", {})
    lines = [
        f"SKILL {path.split('/')[1]}: {bytes_} bytes, bound "
        + str(bound_of(path, root, manifest) if path in bounds else "none")
        for path, bytes_ in skill_sizes(root).items()
    ]
    fixture_line, found = fixture_check(root, manifest)
    landing_line, landing_found = landing_report(root, manifest)
    return [*lines, token_line(size), fixture_line, landing_line], [
        *found,
        *landing_found,
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check", help="verify the component state of a release point"
    )
    check.add_argument("--epic", type=int, required=True, choices=range(1, 9))
    check.add_argument("--root", type=Path, default=PLUGIN)
    budget = commands.add_parser(
        "budget", help="measure the composed request of one session (ADR-46)"
    )
    budget.add_argument("--role", required=True)
    budget.add_argument("--selection", type=Path, required=True)
    budget.add_argument("--prompt-file", type=Path)
    budget.add_argument("--root", type=Path, default=PLUGIN)
    args = parser.parse_args(argv)
    if args.command == "budget":
        return budget_main(args)
    try:
        root = args.root.resolve()
        data = load_manifest()
        found = problems(args.epic, root)
        count = len(required(args.epic, root))
        size, corpus_line, corpus_found = measure_corpus(args.epic, root, data)
        snapshot_line, snapshot_found = snapshot_check(root)
        found += corpus_found + snapshot_found + bound_problems(root, data)
        extra: list[str] = []
        if args.epic == 8:
            extra, fixture_found = epic8_report(root, data, size)
            found += fixture_found
    except ComponentStateError as error:
        print(error, file=sys.stderr)
        return 1
    report = [line for line in (corpus_line, snapshot_line, *extra) if line]
    if found:
        if args.epic == 8:
            for line in report:
                print(line)
        for line in found:
            print(line, file=sys.stderr)
        return 1
    print(f"OK epic {args.epic}: {count} required components present")
    for line in report:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
