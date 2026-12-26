"""A reminder to read a branch with commits by others before running it: a run
executes its hooks and scaffold scripts as you. It is no control, since an
address in a commit can be forged."""

from __future__ import annotations

import json
import pathlib

import select_cases
from _cases import EvalError

_WATCHED = ("plugins/", "tools/plugin-evals/")


def _others_wrote(root: pathlib.Path, commit: str) -> bool:
    """Whether a commit since the base was not written and committed by the
    local git user. The addresses are only compared, never printed or stored."""
    try:
        me = select_cases.git(root, "config", "user.email").strip()
    except EvalError:
        me = ""
    found = select_cases.git(root, "log", "--format=%ae%n%ce", f"{commit}..HEAD")
    return any(address != me for address in found.splitlines())


def check(root: pathlib.Path, base: str, trusted: bool) -> None:
    commit = select_cases.merge_base(root, base)
    if not _others_wrote(root, commit):
        return
    changed = select_cases.changed_files(root, commit)
    listed = [f for f in changed if f.startswith(_WATCHED)]
    if not listed:
        return
    print("This branch has commits by others. Changed files, uncommitted ones")
    print("included, that a run may execute or be granted tools by:")
    # Quoted: a file name may hold line breaks or terminal escapes.
    for name in listed:
        print(f"  {json.dumps(name)}")
    if not trusted:
        raise EvalError(
            "read the whole diff of plugins/ and tools/plugin-evals/ first, then "
            "add --trust-branch"
        )
