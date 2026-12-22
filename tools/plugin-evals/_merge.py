"""Resolve a record that a merge left conflicted, from both sides in git."""

from __future__ import annotations

import pathlib

import _record
import select_cases
from _cases import EvalError, Plugin, read_text


def resolve(root: pathlib.Path, plugin: Plugin) -> None:
    """Merge the two sides while git still lists the file as unmerged."""
    path = plugin.record_path
    if not path.is_file() or not _record.is_conflicted(read_text(path)):
        return
    relative = path.relative_to(root).as_posix()
    sides = []
    for stage in (2, 3):
        try:
            text = select_cases.git(root, "show", f":{stage}:{relative}")
        except EvalError:
            # Not unmerged any more: loading the record says what to do.
            return
        sides.append(_record.parse(text, f"{relative}, side {stage}"))
    cases = {c.name: c for c in plugin.cases()}

    def is_current(name: str, entry: dict) -> bool:
        return name in cases and not _record.is_stale(plugin, cases[name], entry)

    _record.write(path, _record.merge(sides[0], sides[1], is_current))
    print(f"merged both sides of {relative}; check it, then git add it")
