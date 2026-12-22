"""Who wrote the branch: a run executes its hooks and scaffold scripts as you."""

from __future__ import annotations

import pathlib

import select_cases
from _cases import EvalError

_WATCHED = ("plugins/", "tools/plugin-evals/")
# Files that can execute something or grant a tool.
_SUFFIXES = (".sh", ".py", ".js", ".mjs", ".ts", ".json", ".yaml", ".yml")
_MARKDOWN = ("SKILL.md", "prompt.md")
_MARKDOWN_DIRS = ("agents", "commands", "hooks", "scripts", "stubs", "bin")
_DATA = ("tools/plugin-evals/records/", "tools/plugin-evals/baselines/")


def can_execute(relative: str) -> bool:
    if not relative.startswith(_WATCHED) or relative.startswith(_DATA):
        return False
    path = pathlib.PurePosixPath(relative)
    if path.suffix in _SUFFIXES or not path.suffix or path.name in _MARKDOWN:
        return True
    return bool(set(path.parts[:-1]) & set(_MARKDOWN_DIRS))


def _others_wrote(root: pathlib.Path, commit: str) -> bool:
    """Whether a commit since the base is not by the local git user. The
    addresses are only compared, never printed or stored."""
    try:
        me = select_cases.git(root, "config", "user.email").strip()
    except EvalError:
        me = ""
    authors = select_cases.git(root, "log", "--format=%ae", f"{commit}..HEAD")
    return any(a != me for a in authors.splitlines())


def check(root: pathlib.Path, base: str, trusted: bool) -> None:
    commit = select_cases.merge_base(root, base)
    if not _others_wrote(root, commit):
        return
    listed = [f for f in select_cases.changed_files(root, commit) if can_execute(f)]
    if not listed:
        return
    print("This branch has commits by others. Changed files that can execute code")
    print("or grant tools when a case runs:")
    for name in listed:
        print(f"  {name}")
    if not trusted:
        raise EvalError(
            "read the whole diff of plugins/ and tools/plugin-evals/ first, then "
            "add --trust-branch"
        )
