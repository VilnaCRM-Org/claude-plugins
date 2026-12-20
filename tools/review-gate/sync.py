#!/usr/bin/env python3
"""Sync the shared review gate into every plugin, or check for drift.

Source of truth: ``shared/review-gate/``

* ``skill/**``    -> ``plugins/<p>/skills/review-gate/**``
* ``agents/*.md`` -> ``plugins/<p>/agents/``

``skills/review-gate/references/plugin-lenses.md`` is plugin-owned: it is never
written, compared or removed (``--check`` only requires that it exists).

Exit codes: 0 in sync, 1 drift found (``--check``), 2 usage error.
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SKILL_DIR = Path("skills") / "review-gate"
AGENT_DIR = Path("agents")
LENSES = SKILL_DIR / "references" / "plugin-lenses.md"
AGENT_GLOB = "gate-*.md"
IGNORED_PARTS = {"__pycache__"}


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


def _files(base: Path, pattern: str) -> list[Path]:
    return sorted(
        p
        for p in base.glob(pattern)
        if p.is_file() and not IGNORED_PARTS & set(p.parts)
    )


def source_map(root: Path) -> dict[Path, Path]:
    """Map plugin-relative destination path -> shared source file."""
    shared = root / "shared" / "review-gate"
    mapping: dict[Path, Path] = {}
    for src in _files(shared / "skill", "**/*"):
        mapping[SKILL_DIR / src.relative_to(shared / "skill")] = src
    for src in _files(shared / "agents", "*.md"):
        mapping[AGENT_DIR / src.name] = src
    return mapping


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
    """Synced-area files in a plugin that the shared source no longer has."""
    found = _files(plugin / SKILL_DIR, "**/*") + _files(plugin / AGENT_DIR, AGENT_GLOB)
    rels = (p.relative_to(plugin) for p in found)
    return [r for r in rels if r not in mapping and r != LENSES]


def plugin_problems(
    plugin: Path, mapping: dict[Path, Path], allow_missing_lenses: bool
) -> list[str]:
    """Human-readable drift lines for one plugin."""
    problems = []
    for rel, src in mapping.items():
        problem = _file_problem(src, plugin / rel)
        if problem:
            problems.append(f"{plugin.name}/{rel}: {problem}")
    problems += [f"{plugin.name}/{r}: stale" for r in stale_files(plugin, mapping)]
    if not allow_missing_lenses and not (plugin / LENSES).is_file():
        problems.append(f"{plugin.name}/{LENSES}: missing (plugin-owned)")
    return problems


def write_plugin(plugin: Path, mapping: dict[Path, Path]) -> list[str]:
    """Copy the shared files into one plugin; return the paths changed."""
    changed = []
    for rel, src in mapping.items():
        dst = plugin / rel
        if _file_problem(src, dst) is None:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        shutil.copymode(src, dst)
        changed.append(f"{plugin.name}/{rel}")
    for rel in stale_files(plugin, mapping):
        (plugin / rel).unlink()
        changed.append(f"{plugin.name}/{rel} (removed)")
    return changed


def run_check(root: Path, allow_missing_lenses: bool) -> int:
    mapping = source_map(root)
    problems: list[str] = []
    for plugin in plugin_dirs(root):
        problems += plugin_problems(plugin, mapping, allow_missing_lenses)
    for line in problems:
        print(f"REVIEW_GATE_SYNC: {line}")
    if problems:
        print("REVIEW_GATE_SYNC: run python3 tools/review-gate/sync.py --write")
        return 1
    print("REVIEW_GATE_SYNC: in sync")
    return 0


def run_write(root: Path) -> int:
    mapping = source_map(root)
    for plugin in plugin_dirs(root):
        for line in write_plugin(plugin, mapping):
            print(f"wrote {line}")
    print("REVIEW_GATE_SYNC: done")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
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
    if args.write:
        return run_write(root)
    return run_check(root, args.allow_missing_lenses)


if __name__ == "__main__":
    sys.exit(main())
