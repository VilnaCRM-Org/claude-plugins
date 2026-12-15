#!/usr/bin/env python3
"""Offline hosting scope check of Pulumi preview JSON, plus the artifact fetch.

``hosting_scope.py check PATH [--profile F] [--expect-no-changes]`` reads one
preview JSON file, or every ``*.json`` file below a directory, and blocks every
created or changed resource whose type is outside ``policy/hosting-allowlist.json``
(FR-31, ADR-18, ADR-26). Only steps whose ``op`` is not ``same`` and not ``read``
are inspected, so the preview of an unchanged stack passes. The Pulumi stack
type and the provider resources of allowed providers are always in scope. Every
``aws:`` type is blocking unless an approved ``extra_allow`` entry covers it
(ADR-44: greenfield, no AWS fallback), a ``delete`` step included (it is judged on
its old state): a stack that still holds a legacy
resource of a type outside the scope is not converged, so its removal is done
outside this preview check. The generated policy applies the same rule to the same
steps, but only to the allowlist: it knows nothing of ``extra_allow``, which only
this script honours, so conftest and this check can differ for an approved extra
prefix.
Any component
resource (a type ``<package>:<module>:<Type>`` whose step says ``custom: false`` and
whose package is neither ``pulumi`` nor an ``aws`` package) is in scope, whatever its
package, in the Python check and in the generated policy alike; the custom resources
under it are still checked one by one on their own steps. A step that omits
``custom``, or says ``true``, is a provider resource and follows the allowlist:
the rule fails closed.
A profile entry
``hosting_scope.extra_allow`` with ``prefix``, ``approved_by`` and ``approval_ref``
admits one more provider prefix; an entry without all three is ignored. With
``--expect-no-changes`` any step that is not ``same`` or ``read`` is drift and is
blocking, which is the second-run check of a converged stack (NFR-21).

``hosting_scope.py generate-rego`` writes ``policy/hosting-scope.rego`` from the
allowlist so that consumer repositories can run the same rule with conftest. The
package is ``hosting_scope``, so conftest needs ``--namespace hosting_scope``.

``hosting_scope.py fetch --repo R --sha S --profile F --out DIR --allow-network``
finds the preview artifact that platform-repository CI uploaded for the head SHA
with ``gh api`` GET requests only and unpacks it with ``zipfile`` below ``DIR``.
When no artifact of that SHA exists it prints
``not run (preview artifact missing)`` and exits 1. Without ``--allow-network`` it
refuses with exit 2 before it starts ``gh`` (NFR-13). ``--out`` must not pass through
a symbolic link (for example a temp folder that is itself a symbolic link); the
error names the resolved path to use instead.

Exit codes: 0 pass, 1 blocking finding or missing, unsafe or unreadable artifact, 2
input, ``gh`` or write error (a failed write leaves nothing under ``--out``).
No Pulumi command and no credential is used (NFR-4, NFR-13).
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import re
import subprocess  # nosec B404
import sys
import unicodedata
import zipfile
import zlib
from collections.abc import Callable
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from gh_comments import GhError  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = ["check", "fetch", "main", "render_rego"]

Finding = tuple[str, str, str]
Runner = Callable[[list[str]], bytes]

POLICY_DIR = Path(__file__).resolve().parents[1] / "policy"
ALLOWLIST = POLICY_DIR / "hosting-allowlist.json"
REGO = POLICY_DIR / "hosting-scope.rego"
STACK_TYPE = "pulumi:pulumi:"
PROVIDER_TYPE = "pulumi:providers:"
PAGE_SIZE = 100
MAX_PAGES = 10
QUIET_OPS = ("same", "read")
APPROVAL_FIELDS = ("approved_by", "approval_ref")
_COMPONENT_TYPE = re.compile(
    r"[A-Za-z][A-Za-z0-9_-]*:[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?:[A-Za-z0-9_]+"
)
_ALLOWED_PREFIX = re.compile(r"[a-z][a-z0-9_-]*:")
_EXTRA_PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SHA = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})")
_ARTIFACT = re.compile(r"[A-Za-z0-9._-]+")
_DRIVE = re.compile(r"[A-Za-z]:")
MAX_UNPACKED_BYTES = 64 * 1024 * 1024
GH_TIMEOUT = 120
MISSING = "not run (preview artifact missing)"


class ArtifactMissingError(Exception):
    """No unexpired preview artifact of the requested name and head SHA."""


class UnsafeZipError(Exception):
    """The zip would write outside the output directory or is too large."""


def load_allowlist(path: Path = ALLOWLIST) -> list[str]:
    """Return the allowed provider prefixes; raise ``ValueError`` on a bad file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    prefixes = data.get("allowed_prefixes") if isinstance(data, dict) else None
    if (
        not isinstance(prefixes, list)
        or not prefixes
        or not all(
            isinstance(item, str) and _ALLOWED_PREFIX.fullmatch(item)
            for item in prefixes
        )
    ):
        raise ValueError(
            "allowed_prefixes must be a non-empty list of provider prefixes"
        )
    return list(prefixes)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def approved_prefix(entry: Any) -> str | None:
    """The prefix of an ``extra_allow`` entry that is fully approved, else None."""
    if not isinstance(entry, dict):
        return None
    prefix = entry.get("prefix")
    fields = (prefix, *(entry.get(key) for key in APPROVAL_FIELDS))
    if not all(_text(field) for field in fields):
        return None
    if not _EXTRA_PREFIX.fullmatch(prefix) or ":" not in prefix:
        return None
    return prefix


def hosting_scope_node(profile: Path) -> dict[str, Any]:
    """The ``hosting_scope`` mapping of a profile, ``{}`` when absent."""
    doc = miniyaml.loads(profile.read_text(encoding="utf-8"))
    node = doc.get("hosting_scope") if isinstance(doc, dict) else None
    return node if isinstance(node, dict) else {}


def extra_prefixes(node: dict[str, Any]) -> list[str]:
    """Approved extra provider prefixes of a ``hosting_scope`` mapping."""
    entries = node.get("extra_allow")
    if not isinstance(entries, list):
        return []
    found = [approved_prefix(entry) for entry in entries]
    return [prefix for prefix in found if prefix is not None]


def component_type(rtype: str) -> bool:
    """True for a ``<package>:<module>:<Type>`` token of a component resource.

    The package is neither ``pulumi`` nor an ``aws`` package (ADR-44). The token
    alone never admits a type: ``type_allowed`` also needs the step to say
    ``custom: false``, which a provider resource never does.
    """
    return bool(_COMPONENT_TYPE.fullmatch(rtype)) and not rtype.startswith(
        ("pulumi:", "aws")
    )


def type_allowed(rtype: str, prefixes: list[str], component: bool = False) -> bool:
    """True when a resource type is in scope for the given provider prefixes.

    ``component`` is true when the preview step marks the resource as a component
    (``custom`` is exactly ``false``); a component of a project package is in scope.
    """
    if rtype.startswith(STACK_TYPE):
        return True
    if component and component_type(rtype):
        return True
    if rtype.startswith(PROVIDER_TYPE):
        rtype = rtype[len(PROVIDER_TYPE) :] + ":"
    return rtype.startswith(tuple(prefixes))


def _step_state(step: dict[str, Any]) -> dict[str, Any] | None:
    for key in ("newState", "oldState"):
        state = step.get(key)
        if isinstance(state, dict) and isinstance(state.get("type"), str):
            return state
    return None


def _step_findings(
    step: Any, prefixes: list[str], expect_no_changes: bool
) -> list[Finding]:
    if not isinstance(step, dict):
        return [("malformed preview", "-", "a step is not a mapping")]
    op = step.get("op")
    if op in QUIET_OPS:
        return []
    urn = str(step.get("urn", "-"))
    out: list[Finding] = []
    if expect_no_changes:
        out.append(("drift", urn, f"step {op} in a converged stack"))
    state = _step_state(step)
    if state is None:
        out.append(("hosting scope", urn, "the step names no resource type"))
        return out
    rtype = state["type"]
    if not type_allowed(rtype, prefixes, state.get("custom") is False):
        out.append(("hosting scope", rtype, f"type is not allowed (step {op}, {urn})"))
    return out


def check(
    preview: Any,
    allowed: list[str],
    extra: list[str] | None = None,
    expect_no_changes: bool = False,
) -> list[Finding]:
    """Pure core: findings of one parsed preview document."""
    if not isinstance(preview, dict) or not isinstance(preview.get("steps"), list):
        return [("malformed preview", "-", "expected an object with a steps list")]
    prefixes = [*allowed, *(extra or [])]
    out: list[Finding] = []
    for step in preview["steps"]:
        out.extend(_step_findings(step, prefixes, expect_no_changes))
    return out


def render_rego(allowed: list[str]) -> str:
    """The conftest policy generated from the allowlist."""
    items = ",\n".join(f"\t{json.dumps(prefix)}" for prefix in allowed)
    return (
        "# Generated by scripts/hosting_scope.py generate-rego from\n"
        "# policy/hosting-allowlist.json. Do not edit; a test pins this file.\n"
        "package hosting_scope\n\n"
        "import rego.v1\n\n"
        f"allowed_prefixes := [\n{items},\n]\n\n"
        "changed_steps contains step if {\n"
        "\tsome step in input.steps\n"
        '\tnot step.op in {"same", "read"}\n'
        "}\n\n"
        "step_type(step) := step.newState.type\n\n"
        "step_type(step) := step.oldState.type if not step.newState.type\n\n"
        "step_state(step) := step.newState if step.newState.type\n\n"
        "step_state(step) := step.oldState if not step.newState.type\n\n"
        "# Any component (custom: false) whose package is not pulumi or aws* is in\n"
        "# scope; the custom resources under it are checked on their own steps.\n"
        "is_component(step) if {\n"
        "\tstate := step_state(step)\n"
        "\tstate.custom == false\n"
        f"\tregex.match(`^{_COMPONENT_TYPE.pattern}$`, state.type)\n"
        '\tnot startswith(state.type, "pulumi:")\n'
        '\tnot startswith(state.type, "aws")\n'
        "}\n\n"
        f'type_allowed(rtype) if startswith(rtype, "{STACK_TYPE}")\n\n'
        "type_allowed(rtype) if {\n"
        "\tsome prefix in allowed_prefixes\n"
        "\tstartswith(rtype, prefix)\n"
        "}\n\n"
        "type_allowed(rtype) if {\n"
        f'\tstartswith(rtype, "{PROVIDER_TYPE}")\n'
        f'\tname := trim_prefix(rtype, "{PROVIDER_TYPE}")\n'
        "\tsome prefix in allowed_prefixes\n"
        '\tprefix == concat("", [name, ":"])\n'
        "}\n\n"
        "deny contains msg if {\n"
        "\tsome step in changed_steps\n"
        "\trtype := step_type(step)\n"
        "\tnot type_allowed(rtype)\n"
        "\tnot is_component(step)\n"
        '\tmsg := sprintf("hosting scope: resource type %s is not allowed", [rtype])\n'
        "}\n\n"
        "deny contains msg if {\n"
        "\tsome step in changed_steps\n"
        "\tnot step_type(step)\n"
        '\turn := object.get(step, "urn", "-")\n'
        '\tmsg := sprintf("hosting scope: step %s names no resource type", [urn])\n'
        "}\n\n"
        "deny contains msg if {\n"
        "\tsome step in input.steps\n"
        "\tnot is_object(step)\n"
        '\tmsg := "hosting scope: malformed preview: a step is not a mapping"\n'
        "}\n\n"
        "deny contains msg if {\n"
        "\tnot is_array(input.steps)\n"
        '\tmsg := "hosting scope: malformed preview: steps is not a list"\n'
        "}\n"
    )


def default_runner(args: list[str]) -> bytes:
    """Run ``gh`` by argument vector and return raw stdout."""
    try:
        result = subprocess.run(
            ["gh", *args],
            capture_output=True,
            check=False,
            timeout=GH_TIMEOUT,
        )  # nosec B603 B607
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GhError(f"gh could not run: {error}") from error
    if result.returncode != 0:
        detail = redact(result.stderr.decode("utf-8", "replace").strip())
        raise GhError(f"gh exited {result.returncode}: {detail}")
    return result.stdout


def listing(runner: Runner, repo: str, key: str, page: int = 1) -> list[Any]:
    more = f"&page={page}" if page > 1 else ""
    raw = runner(
        [
            "api",
            "--method",
            "GET",
            f"repos/{repo}/actions/artifacts?name={key}&per_page={PAGE_SIZE}{more}",
        ]
    )
    try:
        artifacts = json.loads(raw.decode("utf-8")).get("artifacts")
    except (ValueError, AttributeError) as error:
        raise GhError("gh returned an unexpected artifact listing") from error
    if not isinstance(artifacts, list):
        raise GhError("gh returned an unexpected artifact listing")
    return artifacts


def _head_sha(artifact: dict[str, Any]) -> Any:
    run = artifact.get("workflow_run")
    return run.get("head_sha") if isinstance(run, dict) else None


def find_artifact(artifacts: list[Any], key: str, sha: str) -> int | None:
    """Id of the newest unexpired artifact named ``key`` built for ``sha``."""
    ids = [
        item["id"]
        for item in artifacts
        if isinstance(item, dict)
        and item.get("name") == key
        and not item.get("expired")
        and isinstance(item.get("id"), int)
        and str(_head_sha(item)).lower() == sha.lower()
    ]
    return max(ids) if ids else None


def _member_parts(name: str) -> tuple[str, ...]:
    posix = PurePosixPath(name.replace("\\", "/"))
    if (
        posix.is_absolute()
        or ".." in posix.parts
        or _DRIVE.match(name)
        or not posix.parts
    ):
        raise UnsafeZipError(f"unsafe zip entry {name!r}")
    return posix.parts


NAME_MAX = 255


def _name_max(out: Path) -> int:
    """The longest name the disk under ``out`` holds; 255 when it cannot say.

    A zero or negative answer means the disk states no per-name limit.
    """
    existing = os.path.abspath(out)
    while not os.path.exists(existing):
        existing = os.path.dirname(existing)
    try:
        return os.pathconf(existing, "PC_NAME_MAX")
    except (OSError, ValueError):
        return NAME_MAX


def _path_max() -> int:
    return os.pathconf("/", "PC_PATH_MAX")


def _refuse_long(out: Path, name: str, parts: tuple[str, ...]) -> None:
    """Refuse a name the disk would fail on in the write phase, before any write."""
    limit = _name_max(out)
    if limit > 0 and any(len(os.fsencode(part)) > limit for part in parts):
        raise UnsafeZipError(f"zip entry {name!r} has a name part the disk cannot hold")
    total = len(os.fsencode(os.path.abspath(out))) + len(os.fsencode(name)) + 1
    if total >= _path_max():
        raise UnsafeZipError(f"zip entry {name!r} makes a path over the OS limit")


def _target(out: Path, name: str) -> Path:
    target = out
    parts = _member_parts(name)
    _refuse_long(out, name, parts)
    for part in parts:
        target = target / part
        if target.is_symlink():
            raise UnsafeZipError(f"zip entry {name!r} goes through a symbolic link")
    return target


_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_LINK_ERRORS = (errno.ELOOP, errno.ENOTDIR)


def normalise_out(raw: str) -> Path:
    """The ``--out`` path: ``~`` expanded, a NUL byte refused."""
    if "\0" in raw:
        raise ValueError("--out must not contain a NUL byte")
    try:
        return Path(raw).expanduser()
    except RuntimeError as error:
        raise ValueError(f"--out cannot expand '~': {error}") from error


Made = list[tuple[tuple[str, ...], bool]]


def _enter(
    name: str, parent: int, made: Made | None = None, trail: tuple[str, ...] = ()
) -> int:
    """Open the directory ``name`` below ``parent`` with no link followed; make it.

    A directory this call creates is recorded in ``made`` so a failed unpack can
    remove exactly what it created.
    """
    try:
        return os.open(name, _DIR_FLAGS, dir_fd=parent)
    except FileNotFoundError:
        os.mkdir(name, 0o755, dir_fd=parent)
        if made is not None:
            made.append(((*trail, name), True))
        return os.open(name, _DIR_FLAGS, dir_fd=parent)


def require_descriptor_support() -> None:
    """Refuse early, before any download, a system that cannot unpack safely."""
    if os.name != "posix" or not (
        hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY")
    ):
        raise ValueError(
            "unpacking a preview needs a POSIX system whose os "
            "module has O_NOFOLLOW and O_DIRECTORY"
        )


def _open_out(out: Path) -> int:
    """Open ``out`` as a descriptor, walking each part from ``/``, following no link."""
    require_descriptor_support()
    absolute = Path(os.path.abspath(out))
    fd = os.open("/", _DIR_FLAGS)
    walked = Path("/")
    try:
        for part in absolute.parts[1:]:
            walked = walked / part
            try:
                nxt = _enter(part, fd)
            except OSError as error:
                if error.errno not in _LINK_ERRORS:
                    raise
                raise ValueError(
                    f"--out goes through a symbolic link or a file at {str(walked)!r};"
                    f" use the resolved path {os.path.realpath(out)!r}"
                ) from error
            os.close(fd)
            fd = nxt
    except BaseException:
        os.close(fd)
        raise
    return fd


def _write_member(root: int, name: str, payload: bytes, made: Made) -> None:
    """Create one file below ``root`` through descriptors; a link is refused."""
    *folders, leaf = _member_parts(name)
    fd = os.dup(root)
    try:
        for depth, part in enumerate(folders):
            try:
                nxt = _enter(part, fd, made, tuple(folders[:depth]))
            except OSError as error:
                if error.errno not in _LINK_ERRORS:
                    raise
                raise UnsafeZipError(
                    f"zip entry {name!r} goes through a symbolic link"
                ) from error
            os.close(fd)
            fd = nxt
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(leaf, flags, 0o600, dir_fd=fd), "wb") as stream:
            made.append(((*folders, leaf), False))
            stream.write(payload)
    finally:
        os.close(fd)


def _rollback(root: int, made: Made) -> None:
    """Remove what this unpack created, deepest first, through descriptors."""
    for parts, is_folder in reversed(made):
        fd = os.dup(root)
        try:
            with contextlib.suppress(OSError):
                for part in parts[:-1]:
                    nxt = os.open(part, _DIR_FLAGS, dir_fd=fd)
                    os.close(fd)
                    fd = nxt
                remove = os.rmdir if is_folder else os.unlink
                remove(parts[-1], dir_fd=fd)
        finally:
            os.close(fd)


def _collision_key(parts: tuple[str, ...]) -> tuple[str, ...]:
    """A member path folded the way a case-insensitive or normalizing disk folds it."""
    return tuple(unicodedata.normalize("NFC", p).casefold() for p in parts)


def _refuse_collisions(members: list[zipfile.ZipInfo]) -> None:
    """Refuse two members that one path can hold, and a file that is also a folder.

    Names are compared after NFC normalization and case folding, so ``A.json`` with
    ``a.json``, the composed and the decomposed form of one name, and a file ``Plain``
    with ``plain/x.json`` are refused up front, before anything is written.
    """
    files: set[tuple[str, ...]] = set()
    folders: set[tuple[str, ...]] = set()
    for info in members:
        parts = _collision_key(_member_parts(info.filename))
        if parts in files:
            raise UnsafeZipError(f"duplicate zip entry {info.filename!r}")
        files.add(parts)
        folders.update(parts[:depth] for depth in range(1, len(parts)))
    clash = sorted(files & folders)
    if clash:
        raise UnsafeZipError(
            f"zip entry {'/'.join(clash[0])!r} is both a file and a folder"
        )


_ARCHIVE_ERRORS = (
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    RuntimeError,
    NotImplementedError,
)


def _read_members(
    archive: zipfile.ZipFile, members: list[zipfile.ZipInfo]
) -> list[bytes]:
    """Decompress and CRC-check every member in memory, before anything is written.

    A member is read only up to its declared size, so a forged size cannot make the
    decompressor build a huge buffer; the read to the end of the stream checks the
    CRC, and a member with more or less data than it declares is refused.
    """
    try:
        return [_bounded(archive, info) for info in members]
    except _ARCHIVE_ERRORS as error:
        raise UnsafeZipError(f"unreadable zip entry: {error}") from error


def _bounded(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """Read one member up to its declared size; refuse a short or CRC-bad member.

    A member whose declared size and CRC both describe a prefix of its stream is
    written as that prefix: the reader stops at the declared size, memory stays bounded.
    """
    with archive.open(info) as stream:
        data = stream.read(info.file_size)
        if len(data) != info.file_size:
            raise UnsafeZipError(
                f"zip entry {info.filename!r} is shorter than its declared size"
            )
        if stream.read(1):
            raise UnsafeZipError(f"zip entry {info.filename!r} exceeds its size")
    return data


def unpack(data: bytes, out: Path) -> list[str]:
    """Unpack a preview zip below ``out``; an unsafe entry writes nothing.

    Every member is decompressed and checked in memory first (the size cap bounds
    it), so a bad checksum, a truncated stream, an encrypted or unsupported member
    stops the unpack before the first write. A failure while writing removes what
    this unpack created and is raised as it is (an ``OSError`` exits 2).
    The checks of the first pass (names, links, size) are a preflight. The writes
    themselves go through directory descriptors opened with ``O_NOFOLLOW`` and files
    created with ``O_EXCL``, so a link planted between the check and the write is
    refused instead of followed.
    """
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = [info for info in archive.infolist() if not info.is_dir()]
        for info in members:
            _target(out, info.filename)
        _refuse_collisions(members)
        if sum(info.file_size for info in members) > MAX_UNPACKED_BYTES:
            raise UnsafeZipError("the zip unpacks to more than the size limit")
        payloads = _read_members(archive, members)
        root = _open_out(out)
        made: Made = []
        try:
            for info, payload in zip(members, payloads):
                _write_member(root, info.filename, payload, made)
        except BaseException:
            _rollback(root, made)
            raise
        finally:
            os.close(root)
    return [info.filename for info in members]


def _find_paged(runner: Runner, repo: str, key: str, sha: str) -> int | None:
    """Look through the listing page by page, up to ``MAX_PAGES`` pages."""
    for page in range(1, MAX_PAGES + 1):
        listed = listing(runner, repo, key, page)
        found = find_artifact(listed, key, sha)
        if found is not None or len(listed) < PAGE_SIZE:
            return found
    return None


def symlinked_part(out: Path) -> Path | None:
    """The first symbolic link on the path of ``out``, itself or an existing parent.

    The path is made absolute first and every part up to the root is checked, because
    nothing vouches for the directories above the output. A ``..`` part is refused
    earlier by ``refuse_linked_out``, since making the path absolute would collapse it
    before the parts it passes through could be looked at.
    """
    path = Path(os.path.abspath(out))
    return next((part for part in (path, *path.parents) if part.is_symlink()), None)


def refuse_linked_out(out: Path) -> None:
    """Raise ``ValueError`` for an ``--out`` with a ``..`` part or a link on it."""
    if ".." in out.parts:
        raise ValueError(f"--out must not contain a '..' part, got {str(out)!r}")
    linked = symlinked_part(out)
    if linked is not None:
        raise ValueError(
            f"--out must not be or sit below a symbolic link, got {str(out)!r}"
            f" ({str(linked)!r}); use the resolved path {os.path.realpath(out)!r}"
        )


def _check_fetch_arguments(repo: str, sha: str, key: str, out: Path) -> None:
    if not _REPO.fullmatch(repo) or ".." in repo.split("/"):
        raise ValueError(f"repository must look like owner/name, got {repo!r}")
    if not _SHA.fullmatch(sha):
        raise ValueError("sha must be a full 40 or 64 character hexadecimal commit id")
    if not _ARTIFACT.fullmatch(key) or ".." in key:
        raise ValueError("preview artifact name must be a bare name")
    require_descriptor_support()
    refuse_linked_out(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"--out must be a new or empty directory, got {str(out)!r}")


def fetch(
    repo: str, sha: str, key: str, out: Path, runner: Runner | None = None
) -> list[str]:
    """Download and unpack the preview artifact; GET requests only."""
    _check_fetch_arguments(repo, sha, key, out)
    gh = runner or default_runner
    artifact_id = _find_paged(gh, repo, key, sha)
    if artifact_id is None:
        raise ArtifactMissingError(MISSING)
    data = gh(
        ["api", "--method", "GET", f"repos/{repo}/actions/artifacts/{artifact_id}/zip"]
    )
    return unpack(data, out)


def _preview_files(path: Path) -> list[Path]:
    if path.is_dir():
        files = sorted(path.rglob("*.json"))
        if not files:
            raise ValueError(f"no preview JSON file below {path}")
        return files
    return [path]


def _cmd_check(args: argparse.Namespace) -> int:
    try:
        allowed = load_allowlist()
        extra = (
            extra_prefixes(hosting_scope_node(Path(args.profile)))
            if args.profile
            else []
        )
        files = _preview_files(Path(args.path))
        results = [
            (
                file,
                check(
                    json.loads(file.read_text(encoding="utf-8")),
                    allowed,
                    extra,
                    args.expect_no_changes,
                ),
            )
            for file in files
        ]
    except (OSError, ValueError) as error:
        print(redact(f"ERROR: cannot check the preview: {error}"), file=sys.stderr)
        return 2
    found = False
    for file, findings in results:
        for rule, subject, detail in findings:
            found = True
            print(f"VIOLATION: {rule}: {subject}: {detail} [{file.name}]")
    if found:
        return 1
    print("OK")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    try:
        text = render_rego(load_allowlist(Path(args.allowlist)))
        Path(args.out).write_text(text, encoding="utf-8")
    except (OSError, ValueError) as error:
        print(redact(f"ERROR: cannot generate the policy: {error}"), file=sys.stderr)
        return 2
    print(f"wrote {args.out}")
    return 0


def _artifact_key(profile: str) -> str:
    key = hosting_scope_node(Path(profile)).get("preview_artifact")
    if not isinstance(key, str):
        raise ValueError("the profile has no hosting_scope.preview_artifact")
    return key


def _cmd_fetch(args: argparse.Namespace) -> int:
    if not args.allow_network:
        print("ERROR: fetch needs --allow-network", file=sys.stderr)
        return 2
    try:
        key = _artifact_key(args.profile)
        names = fetch(args.repo, args.sha, key, normalise_out(args.out))
    except ArtifactMissingError:
        print(MISSING)
        return 1
    except (UnsafeZipError, zipfile.BadZipFile) as error:
        print(redact(f"ERROR: unusable preview artifact: {error}"), file=sys.stderr)
        return 1
    except (OSError, ValueError, GhError) as error:
        print(redact(f"ERROR: cannot fetch the preview: {error}"), file=sys.stderr)
        return 2
    print(f"OK: unpacked {len(names)} file(s) into {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hosting scope check of Pulumi previews."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check_cmd = commands.add_parser("check", help="check preview JSON")
    check_cmd.add_argument("path", help="a preview JSON file or a directory of them")
    check_cmd.add_argument("--profile", help="profile with hosting_scope.extra_allow")
    check_cmd.add_argument("--expect-no-changes", action="store_true")
    check_cmd.set_defaults(func=_cmd_check)
    generate = commands.add_parser("generate-rego", help="write the conftest policy")
    generate.add_argument("--allowlist", default=str(ALLOWLIST))
    generate.add_argument("--out", default=str(REGO))
    generate.set_defaults(func=_cmd_generate)
    fetch_cmd = commands.add_parser("fetch", help="download the preview artifact")
    fetch_cmd.add_argument("--repo", required=True)
    fetch_cmd.add_argument("--sha", required=True)
    fetch_cmd.add_argument("--profile", required=True)
    fetch_cmd.add_argument(
        "--out",
        required=True,
        help=(
            "new or empty folder; no part of the path may be a symbolic link "
            "(for example a temp folder that is itself a symbolic link), "
            "and the error names the resolved path"
        ),
    )
    fetch_cmd.add_argument("--allow-network", action="store_true")
    fetch_cmd.set_defaults(func=_cmd_fetch)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
