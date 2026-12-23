#!/usr/bin/env python3
"""Sync the shared review gate and safety rules into the plugins, or check drift.

Source of truth: ``shared/review-gate/``, laid out like an installed plugin:

* ``skills/review-gate/**`` -> ``plugins/<p>/skills/review-gate/**``
* ``agents/<gate agent>.md`` -> ``plugins/<p>/agents/`` (the six gate agents
  only; any other file in a plugin's ``agents/`` is plugin-owned and untouched)

``skills/review-gate/references/plugin-lenses.md`` is plugin-owned: it is never
written, compared or removed (``--check`` only requires that it exists), and a
shared file at that path is refused.

Safety rules: ``shared/safety-rules/hooks/{hooks.json,safety-core.md}`` ->
``plugins/<p>/hooks/``, only for a plugin that has its own
``hooks/safety-plugin.md``. That file is never written, compared or removed. A
plugin without it is skipped, unless it still holds ``safety-core.md``, which is
reported. In a plugin that takes part, any other file in ``hooks/`` and a
``hooks`` key in the manifest are reported too. A shared source that lacks one
of the two files, or has a symlink for one, is refused like the review gate's.

Safety: the tool refuses (exit 2) a shared source without ``SKILL.md`` or
without all six gate agents, with a symlink, or with a lens-map file. A
destination that is a symlink, sits below one, is not a regular file (for
example a directory) or has a non-directory parent is reported as drift and
never written through; a stale symlink or non-file is likewise refused, not
removed. Writes go through a temp file and ``os.replace`` and stay
under ``<root>/plugins``.

Exit codes: 0 in sync, 1 drift found (``--check``) or a write refused,
2 usage error or unusable shared source.
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path("skills") / "review-gate"
AGENT_DIR = Path("agents")
LENSES = SKILL_DIR / "references" / "plugin-lenses.md"
GATE_AGENTS = tuple(
    f"gate-{role}-reviewer.md"
    for role in (
        "fr-nfr",
        "code",
        "security",
        "performance",
        "architecture",
        "qa-ops",
    )
)
IGNORED_PARTS = {"__pycache__"}
MANIFEST = Path(".claude-plugin") / "plugin.json"
SAFETY_CORE = Path("hooks") / "safety-core.md"
SAFETY_PLUGIN = Path("hooks") / "safety-plugin.md"
SAFETY_FILES = (Path("hooks") / "hooks.json", SAFETY_CORE)


def default_root() -> Path:
    return Path(__file__).resolve().parents[2]


def plugin_dirs(root: Path) -> list[Path]:
    """Every ``plugins/<name>`` that carries a plugin manifest."""
    base = root / "plugins"
    if not base.is_dir():
        return []
    return [
        p
        for p in sorted(base.iterdir())
        if (p / ".claude-plugin" / "plugin.json").is_file()
    ]


def walk(base: Path) -> list[Path]:
    """Files and symlinks below ``base``; symlinked directories are not entered."""
    found: list[Path] = []
    for here, dirs, names in os.walk(base, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_PARTS)
        found += [Path(here) / n for n in names]
        found += [Path(here) / d for d in dirs if (Path(here) / d).is_symlink()]
    return sorted(found)


def shared_dir(root: Path) -> Path:
    return root / "shared" / "review-gate"


def source_map(root: Path) -> dict[Path, Path]:
    """Map plugin-relative destination path -> shared source file."""
    shared = shared_dir(root)
    skill = shared / SKILL_DIR
    mapping: dict[Path, Path] = {}
    for src in walk(skill):
        mapping[SKILL_DIR / src.relative_to(skill)] = src
    for name in GATE_AGENTS:
        mapping[AGENT_DIR / name] = shared / "agents" / name
    return mapping


def safety_dir(root: Path) -> Path:
    return root / "shared" / "safety-rules"


def present(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def plugin_map(root: Path, plugin: Path, mapping: dict[Path, Path]) -> dict[Path, Path]:
    """``mapping``, plus the safety files when the plugin takes part."""
    if not present(plugin / SAFETY_PLUGIN):
        return mapping
    safety = {rel: safety_dir(root) / rel for rel in SAFETY_FILES}
    return {**mapping, **safety}


def manifest_has_hooks(plugin: Path) -> bool:
    """True also for a manifest that cannot be read as a JSON object."""
    try:
        text = (plugin / MANIFEST).read_text(encoding="utf-8")
        manifest = json.loads(text)
    except (OSError, ValueError):
        return True
    return not isinstance(manifest, dict) or "hooks" in manifest


def other_hooks(plugin: Path) -> list[str]:
    """Hooks a participating plugin has beside the synced safety hook."""
    expected = {*SAFETY_FILES, SAFETY_PLUGIN}
    rels = (p.relative_to(plugin) for p in walk(plugin / "hooks"))
    problems = [
        f"{plugin.name}/{rel}: not part of the safety rules"
        for rel in rels
        if rel not in expected
    ]
    if manifest_has_hooks(plugin):
        problems.append(f"{plugin.name}/{MANIFEST}: declares hooks or is unreadable")
    return problems


def safety_problems(plugin: Path) -> list[str]:
    """What is wrong around the plugin's own part of the safety rules."""
    name = f"{plugin.name}/{SAFETY_PLUGIN}"
    if present(plugin / SAFETY_PLUGIN):
        unsafe = unsafe_reason(plugin, SAFETY_PLUGIN)
        own = [f"{name}: {unsafe}"] if unsafe else []
        return own + other_hooks(plugin)
    if present(plugin / SAFETY_CORE):
        return [f"{name}: missing (plugin-owned)"]
    return []


def safety_source_errors(root: Path) -> list[str]:
    """Required once the shared directory or any plugin's part exists."""
    used = safety_dir(root).exists() or any(
        present(p / SAFETY_PLUGIN) or present(p / SAFETY_CORE)
        for p in plugin_dirs(root)
    )
    errors = []
    for rel in SAFETY_FILES if used else ():
        src = safety_dir(root) / rel
        if src.is_symlink():
            errors.append(f"shared source file is a symlink: {rel}")
        elif not src.is_file():
            errors.append(f"shared source lacks {rel}")
    return errors


def source_errors(root: Path) -> list[str]:
    """Reasons the shared source cannot be synced (empty list means usable)."""
    shared = shared_dir(root)
    errors = []
    if not (shared / SKILL_DIR / "SKILL.md").is_file():
        errors.append(f"shared source lacks {SKILL_DIR / 'SKILL.md'}")
    for name in GATE_AGENTS:
        if not (shared / "agents" / name).is_file():
            errors.append(f"shared source lacks agents/{name}")
    if not errors:
        errors += _mapping_errors(source_map(root))
    return errors + safety_source_errors(root)


def _mapping_errors(mapping: dict[Path, Path]) -> list[str]:
    errors = []
    if LENSES in mapping:
        errors.append(f"shared source must not contain plugin-owned {LENSES}")
    for rel, src in mapping.items():
        if src.is_symlink():
            errors.append(f"shared source file is a symlink: {rel}")
    return errors


def unsafe_reason(plugin: Path, rel: Path) -> str | None:
    """Why ``plugin/rel`` must not be written: a symlink in its path, a
    non-directory where a parent directory belongs, or anything but a regular
    file (for example a directory) at the destination itself."""
    current = plugin
    if plugin.parent.is_symlink() or plugin.is_symlink():
        return "symlinked plugin directory"
    last = len(rel.parts) - 1
    for index, part in enumerate(rel.parts):
        current = current / part
        if current.is_symlink():
            return "symlinked path"
        if index < last and current.exists() and not current.is_dir():
            return "parent is not a directory"
    if current.exists() and not current.is_file():
        return "not a regular file"
    return None


def _is_exec(path: Path) -> bool:
    return bool(path.stat().st_mode & 0o111)


def _file_problem(src: Path, dst: Path) -> str | None:
    if not dst.is_file():
        return "missing"
    if src.read_bytes() != dst.read_bytes():
        return "drifted"
    if _is_exec(src) and not _is_exec(dst):
        return "not executable"
    return None


def stale_files(plugin: Path, mapping: dict[Path, Path]) -> list[Path]:
    """Skill-area files in a plugin that the shared source no longer has."""
    rels = (p.relative_to(plugin) for p in walk(plugin / SKILL_DIR))
    return [r for r in rels if r not in mapping and r != LENSES]


def plugin_problems(
    plugin: Path, mapping: dict[Path, Path], allow_missing_lenses: bool
) -> list[str]:
    """Human-readable drift lines for one plugin."""
    problems = []
    for rel, src in mapping.items():
        unsafe = unsafe_reason(plugin, rel)
        problem = unsafe or _file_problem(src, plugin / rel)
        if problem:
            problems.append(f"{plugin.name}/{rel}: {problem}")
    for rel in stale_files(plugin, mapping):
        problems.append(f"{plugin.name}/{rel}: {unsafe_reason(plugin, rel) or 'stale'}")
    if not allow_missing_lenses and not (plugin / LENSES).is_file():
        problems.append(f"{plugin.name}/{LENSES}: missing (plugin-owned)")
    return problems


def atomic_copy(src: Path, dst: Path) -> None:
    """Copy ``src`` over ``dst`` through a temp file in the same directory."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=".sync-")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(src.read_bytes())
        shutil.copymode(src, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def write_plugin(
    plugin: Path, mapping: dict[Path, Path]
) -> tuple[list[str], list[str]]:
    """Copy the shared files into one plugin; return (changed, refused)."""
    changed, refused = [], []
    for rel, src in mapping.items():
        unsafe = unsafe_reason(plugin, rel)
        if unsafe:
            refused.append(f"{plugin.name}/{rel}: {unsafe}")
        elif _file_problem(src, plugin / rel) is not None:
            atomic_copy(src, plugin / rel)
            changed.append(f"{plugin.name}/{rel}")
    for rel in stale_files(plugin, mapping):
        unsafe = unsafe_reason(plugin, rel)
        if unsafe:
            refused.append(f"{plugin.name}/{rel}: {unsafe}")
        else:
            (plugin / rel).unlink()
            changed.append(f"{plugin.name}/{rel} (removed)")
    return changed, refused


def run_check(root: Path, allow_missing_lenses: bool) -> int:
    mapping = source_map(root)
    problems: list[str] = []
    for plugin in plugin_dirs(root):
        files = plugin_map(root, plugin, mapping)
        problems += plugin_problems(plugin, files, allow_missing_lenses)
        problems += safety_problems(plugin)
    for line in problems:
        print(f"REVIEW_GATE_SYNC: {line}")
    if problems:
        print("REVIEW_GATE_SYNC: run python3 tools/review-gate/sync.py --write")
        return 1
    print("REVIEW_GATE_SYNC: in sync")
    return 0


def run_write(root: Path) -> int:
    mapping = source_map(root)
    refused: list[str] = []
    for plugin in plugin_dirs(root):
        files = plugin_map(root, plugin, mapping)
        changed, plugin_refused = write_plugin(plugin, files)
        refused += plugin_refused + safety_problems(plugin)
        for line in changed:
            print(f"wrote {line}")
    for line in refused:
        print(f"REVIEW_GATE_SYNC: refused {line}")
    print("REVIEW_GATE_SYNC: done" if not refused else "REVIEW_GATE_SYNC: incomplete")
    return 1 if refused else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="copy shared -> plugins")
    mode.add_argument("--check", action="store_true", help="exit 1 on drift")
    parser.add_argument(
        "--allow-missing-lenses",
        action="store_true",
        help="do not fail --check when a plugin lacks plugin-lenses.md",
    )
    parser.add_argument("--root", type=Path, default=None, help="repository root")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = (args.root or default_root()).resolve()
    errors = source_errors(root)
    for line in errors:
        print(f"REVIEW_GATE_SYNC: {line}", file=sys.stderr)
    if errors:
        return 2
    if args.write:
        return run_write(root)
    return run_check(root, args.allow_missing_lenses)


if __name__ == "__main__":
    sys.exit(main())
