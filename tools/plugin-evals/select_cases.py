#!/usr/bin/env python3
"""Turn changed files into a case list.

``changed``: the cases whose recorded result no longer matches what they cover;
without a record entry, those of the components changed since the base. A
changed skill description adds the trigger cases of its siblings and all quiet
cases. ``core`` adds the safety cases, also those that cover the whole plugin,
and the smoke set. ``full`` is every case.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _record  # noqa: E402
from _cases import (  # noqa: E402
    Case,
    EvalError,
    Plugin,
    load_plugins,
    parse_frontmatter,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = "origin/main"
MODES = ("changed", "core", "full")
_LAYER_ORDER = ("trigger", "safety", "outcome", "commands", "agents", "e2e")


def git(root: pathlib.Path, *args: str) -> str:
    executable = shutil.which("git")
    if not executable:
        raise EvalError("git is not on PATH")
    # A fixed argv without a shell; the only free value is the base ref.
    done = subprocess.run(  # nosec B603
        [executable, "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise EvalError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def merge_base(root: pathlib.Path, base: str) -> str:
    if base.startswith("-"):
        raise EvalError(f"not a git ref: {base}")
    try:
        return git(root, "merge-base", base, "HEAD").strip()
    except EvalError as exc:
        raise EvalError(f"{exc} (try 'git fetch origin main')") from exc


def changed_files(root: pathlib.Path, commit: str) -> list[str]:
    """Repository paths changed since ``commit``, committed or not."""
    tracked = git(root, "diff", "--name-only", "--no-renames", "-z", commit)
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({p for p in (tracked + untracked).split("\0") if p})


def plugin_changes(root: pathlib.Path, plugin: Plugin, files: list[str]) -> list[str]:
    """The changed paths inside one plugin, relative to it."""
    prefix = plugin.root.relative_to(root).as_posix() + "/"
    return [f[len(prefix) :] for f in files if f.startswith(prefix)]


def _under(path: str, parent: str) -> bool:
    parent = parent.rstrip("/")
    return path == parent or path.startswith(parent + "/")


def _covered_paths(plugin: Plugin, case: Case, before: dict) -> list[str]:
    """Where a change makes this case's result out of date."""
    components = plugin.components()
    paths = [case.path.relative_to(plugin.root).as_posix(), "evals/mocks"]
    for name in case.components:
        if name in components:
            paths.append(components[name].relative_to(plugin.root).as_posix())
        paths += plugin.shared_paths(name) + plugin.shared_paths(name, before)
    return paths


def _is_rerouted(plugin: Plugin, case: Case, described: set, before: dict) -> bool:
    """A new description moves its own, its siblings' and all quiet cases."""
    if case.layer != "trigger" or not described:
        return False
    if case.group == "quiet":
        return True
    moved = plugin.rerouted(described) | plugin.rerouted(described, before)
    return any(f"skill-{s}" in case.components for s in moved)


def _deps_changed(plugin: Plugin, case: Case, changed: list, before: dict) -> bool:
    """A changed entry reaches its component and, for siblings, both skills."""
    if "evals/deps.json" not in changed:
        return False
    now = plugin.deps()
    moved: set[str] = set()
    for name in {*now, *before}:
        old, new = before.get(name) or [], now.get(name) or []
        if old != new:
            differing = {str(x) for x in old} ^ {str(x) for x in new}
            moved |= {name, *(x for x in differing if x.startswith("skill-"))}
    return bool(moved & set(case.components))


def is_affected(
    plugin: Plugin,
    case: Case,
    changed: list[str],
    described: set[str],
    before: dict | None = None,
) -> bool:
    """Whether the files changed since the base reach this case. ``before`` is
    ``deps.json`` as it was there."""
    before = plugin.deps() if before is None else before
    if _is_rerouted(plugin, case, described, before):
        return True
    if _deps_changed(plugin, case, changed, before):
        return True
    if case.whole_plugin and any(plugin.is_behavior_path(p) for p in changed):
        return True
    covered = _covered_paths(plugin, case, before)
    return any(_under(path, parent) for path in changed for parent in covered)


def text_at(root: pathlib.Path, commit: str, relative: str) -> str | None:
    """The file as it was at ``commit``, or None when it did not exist."""
    if not git(root, "ls-tree", "--name-only", commit, "--", relative).strip():
        return None
    # As read_text does: a BOM is not part of the text.
    return git(root, "show", f"{commit}:{relative}").removeprefix("\ufeff")


def descriptions_at(root: pathlib.Path, plugin: Plugin, commit: str) -> dict:
    prefix = plugin.root.relative_to(root).as_posix()
    listed = git(root, "ls-tree", "--name-only", commit, f"{prefix}/skills/")
    found = {}
    for directory in listed.splitlines():
        text = text_at(root, commit, f"{directory}/SKILL.md")
        if text is not None:
            head = parse_frontmatter(text, root / directory / "SKILL.md")
            found[directory.rsplit("/", 1)[-1]] = str(head.get("description", ""))
    return found


def changed_descriptions(root: pathlib.Path, plugin: Plugin, commit: str) -> set[str]:
    """Skills added, removed or given another description since ``commit``."""
    now = plugin.descriptions()
    before = descriptions_at(root, plugin, commit)
    return {s for s in {*before, *now} if before.get(s) != now.get(s)}


def deps_at(root: pathlib.Path, plugin: Plugin, commit: str) -> dict:
    relative = (plugin.evals / "deps.json").relative_to(root).as_posix()
    text = text_at(root, commit, relative)
    try:
        found = json.loads(text) if text else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


@dataclasses.dataclass(frozen=True)
class Changes:
    """What differs from the base, for one plugin."""

    files: list[str]
    described: set[str]
    deps: dict

    def affects(self, plugin: Plugin, case: Case) -> bool:
        return is_affected(plugin, case, self.files, self.described, self.deps)


def changes(
    root: pathlib.Path, plugin: Plugin, commit: str, files: list[str]
) -> Changes:
    return Changes(
        plugin_changes(root, plugin, files),
        changed_descriptions(root, plugin, commit),
        deps_at(root, plugin, commit),
    )


def _order(case: Case) -> tuple[int, str]:
    layer = case.layer
    index = _LAYER_ORDER.index(layer) if layer in _LAYER_ORDER else len(_LAYER_ORDER)
    return index, case.name


def _outdated(plugin: Plugin, case: Case, found: Changes, record: dict) -> bool:
    """A recorded case goes by its hashes, any other by the diff."""
    entry = record["cases"].get(case.name)
    if entry:
        return _record.is_stale(plugin, case, entry)
    return found.affects(plugin, case)


def _wanted(
    plugin: Plugin, case: Case, mode: str, found: Changes, record: dict
) -> bool:
    if case.whole_plugin:
        # Dear to run: safety cases before review, end-to-end before a release.
        safety = "safety" in {case.layer, *case.tags}
        return mode == "core" and safety
    if mode == "core" and {"safety", "smoke"} & set(case.tags):
        return True
    return _outdated(plugin, case, found, record)


def select(
    plugin: Plugin, mode: str, found: Changes | None, record: dict | None
) -> list[Case]:
    cases = plugin.cases()
    if mode != "full" and found:
        record = record or _record.empty_record()
        cases = [c for c in cases if _wanted(plugin, c, mode, found, record)]
    return sorted(cases, key=_order)


def _note_stale(plugin: Plugin, record: dict | None) -> None:
    """Say what is out of date in a plugin that the branch did not touch."""
    entries = (record or _record.empty_record())["cases"]
    stale = sum(
        _record.is_stale(plugin, c, entries[c.name])
        for c in plugin.cases()
        if c.name in entries
    )
    if stale:
        print(
            f"note: {plugin.name}: {stale} stale result(s), not run: no file of "
            "the plugin changed since the base",
            file=sys.stderr,
        )


def select_all(
    root: pathlib.Path, mode: str, base: str, names: list[str] | None
) -> list[tuple[Plugin, list[Case]]]:
    """The selected cases of each plugin that has any. ``changed`` leaves out
    a plugin without a changed file, and says what is stale there."""
    plugins = load_plugins(root, names)
    commit = None if mode == "full" else merge_base(root, base)
    files = [] if commit is None else changed_files(root, commit)
    selected = []
    for plugin in plugins:
        found = None if commit is None else changes(root, plugin, commit, files)
        record = _record.load(plugin.record_path)
        if mode == "changed" and found and not found.files:
            _note_stale(plugin, record)
        else:
            cases = select(plugin, mode, found, record)
            if cases:
                selected.append((plugin, cases))
    return selected


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--plugin", action="append")
    parser.add_argument("--mode", choices=MODES, default="changed")
    parser.add_argument("--base", default=BASE)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        selected = select_all(args.root.resolve(), args.mode, args.base, args.plugin)
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for plugin, cases in selected:
        for case in cases:
            print(f"{plugin.name} {case.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
