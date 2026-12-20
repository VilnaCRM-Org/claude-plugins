#!/usr/bin/env python3
"""Write and restore the managed governance block (FR-10).

The block sits between ``<!-- devops-sdlc:begin -->`` and
``<!-- devops-sdlc:end -->`` in ``CLAUDE.md`` and ``AGENTS.md`` of a repository.
A marker line counts only outside fenced code blocks and may carry trailing
text after the marker; that text is kept on its own line beside the block. The
first well-ordered pair is replaced in place; further pairs and orphan markers
are removed; when no pair remains the block is appended after one blank line,
and a code fence still open at the end of the file is closed first. Text
outside the markers keeps its bytes and line endings, so a second run changes
nothing.

Usage: ``inject_governance.py --root DIR [--check]``

Exit codes: 0 success, 1 ``--check`` found a file whose block differs,
2 usage error or a target that cannot be written safely.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
import tempfile
from pathlib import Path

BEGIN = "<!-- devops-sdlc:begin -->"
END = "<!-- devops-sdlc:end -->"
FILES = ("CLAUDE.md", "AGENTS.md")

BLOCK_LINES = (
    BEGIN,
    "",
    "## devops-sdlc governance (managed block — do not edit between markers)",
    "",
    "The devops-sdlc plugin writes this block and restores it when its setup "
    "command runs again. The values it refers to live in the project profile "
    "`.claude/devops-sdlc.yml`, which is committed together with this block.",
    "",
    "- Skill triage: before implementation or review work, every plugin skill "
    "receives a recorded verdict, EXECUTE with evidence or NOT APPLICABLE with a "
    "reason. The rule is: every skill verdict recorded, no silent skips. A full "
    "skill body is loaded only on EXECUTE.",
    "- Repository rules first: `AGENTS.md` and the skills listed in "
    "`.claude/skills/README.md` win over a plugin skill of the same name; the "
    "plugin skill adds only its loop, its evidence format and its escalation block.",
    "- Tighten-only quality bars: the `quality.*` keys of the profile may only "
    "equal or tighten the values of the gates, and a file listed in "
    "`protected-config.toml` is never changed to make a check pass.",
    "- Execution through make: every tool runs through the target that the `make.*` "
    "keys of the profile map; the order of the checks is the verification section "
    "of `AGENTS.md`.",
    "- Commits and pull-request titles use the form type(#issue): subject, and the "
    "git hooks are never bypassed.",
    "- Protected configuration is escalated to a maintainer with the approval "
    "label, never edited by an agent.",
    "- Review gate required before finish: the shared six-reviewer review gate "
    "(FR/NFR, code, security, performance, architecture, QA and ops) must pass on "
    "the head commit before any finish step marks a pull request ready, reports a "
    "task done or posts a result record. A non-zero gate check blocks the finish; a "
    "new push invalidates the pass; /do-sdlc-review-gate runs it on its own.",
    "- Plugin commands, named here in prose: /do-sdlc drives a change from issue to "
    "finished pull request; /do-sdlc-setup restores this block; /do-sdlc-issue, "
    "/do-sdlc-plan, /do-sdlc-implement, /do-sdlc-review, /do-sdlc-qa, "
    "/do-sdlc-review-gate and /do-sdlc-finish-pr run one step each.",
    "",
    END,
)


def render_block(newline: str) -> str:
    """The block text, markers included, ending in one newline."""
    return newline.join(BLOCK_LINES) + newline


def _fence_run(text: str) -> tuple[str, int, str] | None:
    """(char, run length, rest) when the line can open or close a fence."""
    stripped = text.lstrip(" \t")
    char = stripped[:1]
    if char not in ("`", "~"):
        return None
    run = len(stripped) - len(stripped.lstrip(char))
    if run < 3:
        return None
    return char, run, stripped[run:]


def _next_fence(
    fence: tuple[str, int] | None, text: str
) -> tuple[tuple[str, int] | None, bool]:
    """The fence state after a line, and whether the line is a fence line."""
    run = _fence_run(text)
    if run is None:
        return fence, False
    if fence is None:
        return (run[0], run[1]), True
    closes = run[0] == fence[0] and run[1] >= fence[1] and not run[2].strip()
    return (None if closes else fence), closes


def _marker(text: str) -> tuple[bool, str] | None:
    """(is begin marker, trailing text) when the line is a marker line."""
    stripped = text.strip()
    for marker in (BEGIN, END):
        rest = stripped[len(marker) :]
        if stripped.startswith(marker) and (not rest or rest[0].isspace()):
            return marker == BEGIN, rest.strip()
    return None


def _scan(lines: list[str]) -> tuple[list[tuple[int, bool]], tuple[str, int] | None]:
    """Marker lines outside fences and the fence still open at the end."""
    found: list[tuple[int, bool]] = []
    fence: tuple[str, int] | None = None
    for index, line in enumerate(lines):
        text = line.rstrip("\r\n")
        fence, is_fence_line = _next_fence(fence, text)
        marker = None if fence is not None or is_fence_line else _marker(text)
        if marker is not None:
            found.append((index, marker[0]))
    return found, fence


def find_markers(lines: list[str]) -> list[tuple[int, bool]]:
    """Indexes of marker lines outside fences, each with True for a begin marker."""
    return _scan(lines)[0]


def _pair_up(
    markers: list[tuple[int, bool]],
) -> tuple[list[tuple[int, int]], set[int]]:
    """Well-ordered begin/end pairs and the orphan marker indexes."""
    pairs: list[tuple[int, int]] = []
    orphans: set[int] = set()
    opened: int | None = None
    for index, is_begin in markers:
        if is_begin and opened is not None:
            orphans.add(opened)
        if is_begin:
            opened = index
        elif opened is None:
            orphans.add(index)
        else:
            pairs.append((opened, index))
            opened = None
    orphans.update([] if opened is None else [opened])
    return pairs, orphans


def plan(markers: list[tuple[int, bool]]) -> tuple[tuple[int, int] | None, set[int]]:
    """The kept pair (or None) and the marker or block lines that must go."""
    pairs, drop = _pair_up(markers)
    for begin, end in pairs[1:]:
        drop.update(range(begin, end + 1))
    return (pairs[0] if pairs else None), drop


def _trailing(line: str, newline: str) -> list[str]:
    """The text that followed a marker on its line, as a line of its own."""
    marker = _marker(line.rstrip("\r\n"))
    rest = marker[1] if marker else ""
    return [rest + newline] if rest else []


def _splice(
    lines: list[str],
    kept: tuple[int, int] | None,
    drop: set[int],
    block: str,
    newline: str,
) -> list[str]:
    """The lines without dropped ones, the kept pair replaced by the block."""
    out: list[str] = []
    for index, line in enumerate(lines):
        if kept and index == kept[0]:
            out.extend(_trailing(line, newline) + [block])
        elif kept and index == kept[1]:
            out.extend(_trailing(line, newline))
        elif not (kept and kept[0] < index < kept[1]) and index not in drop:
            out.append(line)
    return out


def apply_block(text: str | None) -> str:
    """The new file content for the current content (None when absent)."""
    if text is None:
        return render_block("\n")
    newline = "\r\n" if "\r\n" in text else "\n"
    block = render_block(newline)
    lines = text.splitlines(keepends=True)
    markers, fence = _scan(lines)
    kept, drop = plan(markers)
    out = _splice(lines, kept, drop, block, newline)
    return "".join(out) if kept else _append(out, block, newline, fence)


def _append(
    out: list[str], block: str, newline: str, fence: tuple[str, int] | None
) -> str:
    """Append the block after exactly one blank line, closing an open fence."""
    while out and not out[-1].strip():
        out.pop()
    if out:
        if not out[-1].endswith("\n"):
            out[-1] += newline
        if fence is not None:
            out.append(fence[0] * fence[1] + newline)
        out.append(newline)
    out.append(block)
    return "".join(out)


def read_target(path: Path) -> str | None:
    """The text of a regular file (symlinks refused), or None if it is absent."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        handle = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError(f"cannot read {path.name}: {error.strerror}") from error
    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"refusing {path.name}: not a regular file")
        return stream.read().decode("utf-8", "surrogateescape")


def atomic_write(path: Path, text: str) -> None:
    """Replace the file through a temporary file in the same directory."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".inject-governance-")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(text.encode("utf-8", "surrogateescape"))
        if path.exists():
            os.chmod(name, stat.S_IMODE(path.stat().st_mode))
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def process(root: Path, check: bool) -> tuple[list[str], list[str]]:
    """Return (status lines, names of files that differ); write unless ``check``."""
    plans = []
    for name in FILES:
        path = root / name
        old = read_target(path)
        plans.append((name, path, old, apply_block(old)))
    lines: list[str] = []
    differing: list[str] = []
    for name, path, old, new in plans:
        status = (
            "CREATED" if old is None else ("UNCHANGED" if old == new else "UPDATED")
        )
        if status != "UNCHANGED":
            differing.append(name)
            if not check:
                atomic_write(path, new)
        lines.append(f"{status}: {name}")
    return lines, differing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write and restore the managed governance block."
    )
    parser.add_argument(
        "--root", required=True, help="repository root holding the two files"
    )
    parser.add_argument(
        "--check", action="store_true", help="report differing files, write nothing"
    )
    args = parser.parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():
        print(f"inject_governance: not a directory: {args.root}", file=sys.stderr)
        return 2
    try:
        lines, differing = process(root, args.check)
    except (ValueError, OSError) as error:
        print(f"inject_governance: {error}", file=sys.stderr)
        return 2
    if args.check:
        for name in differing:
            print(name)
        return 1 if differing else 0
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
