#!/usr/bin/env python3
"""Offline discovery of the Kubernetes and hosting-layer targets of a repository.

Story 1.13 (FR-8, NFR-5, NFR-20). ``discover(repo)`` walks the repository once,
bounded and without following symlinks, and reports:

* Helm charts (a library chart is in ``charts`` and in ``library_charts``),
  Kustomize bases, Tiltfiles, k3d configuration files and Pulumi roots;
* the platform repository root (the directory with ``deploy/chart/release.yaml``);
* the ``deploy/chart``, ``deploy/flags`` and ``deploy/routes`` directories of the root;
* Argo Rollouts ``Rollout`` and ``AnalysisTemplate`` files;
* ``ClusterImagePolicy`` directories and conftest (``*.rego``) policy directories;
* the flag files ``deploy/flags/test.yaml`` and ``deploy/flags/prod.yaml``;
* the ``make.*`` map, read from the text of the root Makefile (Make is never run).

A platform root is found at any depth, but ``deploy_dirs``, ``flag_files`` and the
Makefile are looked up at the repository root only: a platform repository nested in
a monorepo is reported in ``platform_roots`` and its flags are not read until the
repository is discovered from that directory. The empty repository has no golden
profile on purpose: ``generate-profile`` exits 1 there because a profile needs one
target.

``build_profile(report, ...)`` turns that report into the version 2 profile, a plain
mapping in a fixed key order so ``miniyaml.dumps`` writes the same bytes every time
(NFR-20). Nothing in this module starts a process, opens a socket or writes a file.

Story 8.23 (FR-67, FR-73, FR-81, NFR-33) adds ``platform_blocks(repo)``: when the
profile of the repository holds the ``components``, ``companions`` or ``mcp`` block,
it returns the text lines that a platform run starts from (the phase, the hash of the
component catalog, the count of components whose globs match files of the tree, the
declared companion names and the declared MCP server ids). A repository without
those blocks, or without a profile, gives no line. Only names and ids are printed:
a credential variable name or value never is. ``discovery.py [--repo DIR]`` prints
the lines and exits 0, or exits 2 when the profile or the tree cannot be read.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import miniyaml  # noqa: E402
import redaction  # noqa: E402

__all__ = [
    "DiscoveryError",
    "build_profile",
    "default_sections",
    "discover",
    "main",
    "platform_blocks",
    "project_identity",
]

MAX_FILES = 10_000
MAX_FILE_BYTES = 1_000_000
MAX_TARGETS = 100
SKIP_DIRS = frozenset(
    {
        ".git",
        ".terraform",
        ".pulumi",
        ".venv",
        "venv",
        "node_modules",
        "vendor",
        "__pycache__",
        ".artifacts",
        "dist",
        "build",
        "coverage",
        "htmlcov",
        ".cache",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)
MAKEFILES = ("GNUmakefile", "makefile", "Makefile")
DEPLOY_DIRS = ("chart", "flags", "routes")
FLAG_ENVIRONMENTS = ("test", "prod")
KUSTOMIZE_NAMES = frozenset(
    {"kustomization.yaml", "kustomization.yml", "Kustomization"}
)
PULUMI_NAMES = frozenset({"Pulumi.yaml", "Pulumi.yml"})
YAML_SUFFIXES = frozenset({".yaml", ".yml"})
RELEASE_SUFFIX = "deploy/chart/release.yaml"
DEFAULT_REPO_OWNER = "example"
TARGET_ORDER = ("helm", "kustomize", "tilt", "k3d", "platform", "pulumi", "policy")

# The version 2 keys, in the order of ``validate_profile.MAKE_KEYS``.
MAKE_KEYS = (
    "helm_lint",
    "helm_template",
    "kubeconform",
    "kube_linter",
    "policy_test",
    "trivy_config",
    "trivy_image",
    "trivy_fs",
    "promtool",
    "conftest",
    "contract_lint",
    "k3d_up",
    "deploy_local",
    "rollout_dryrun",
    "shadow_e2e",
    "stack_up",
    "stack_test",
    "stack_logs",
    "stack_down",
    "k3d_down",
    "ci_list",
    "pulumi_validate",
)
DEFAULT_GATES = (
    "G1",
    "G2",
    "G3",
    "G4",
    "G5",
    "G6",
    "G7",
    "G8",
    "R1",
    "R2",
    "RS",
    "R3",
    "R4",
    "fr-nfr-gate",
)
DEFAULT_MODELS = {
    "review": "claude-opus-5-5",
    "judge": "claude-opus-5-5",
    "plan": "claude-sonnet-5-5",
    "implement": "claude-sonnet-5-5",
}
DEFAULT_PLATFORM_CONTRACT = "contract/platform-contract.yml"

# A rule line: optional leading spaces (a tab starts a recipe line, so it is not
# allowed), one or more target names, optional spaces, then a colon that does not
# start an assignment (``:=``, ``::=``). Pattern rules and ``.PHONY`` do not start
# with a letter or digit and never match.
_MAKE_RULE = re.compile(
    r"^ *([A-Za-z0-9][A-Za-z0-9_.-]*(?:[ \t]+[A-Za-z0-9][A-Za-z0-9_.-]*)*)"
    r"[ \t]*:(?!:?=)",
    re.MULTILINE,
)
_KIND = re.compile(r"^kind:[ \t]*['\"]?([A-Za-z]+)['\"]?[ \t]*(?:#.*)?$", re.MULTILINE)
_DOCUMENT_SPLIT = re.compile(r"^---[ \t]*(?:#.*)?$", re.MULTILINE)
_API = re.compile(r"^apiVersion:[ \t]*['\"]?([A-Za-z0-9./-]+)", re.MULTILINE)
_LIBRARY = re.compile(r"^type:[ \t]*['\"]?library['\"]?[ \t]*(?:#.*)?$", re.MULTILINE)
_ORIGIN = re.compile(r'^\[remote "origin"\]\s*$')
_URL = re.compile(r"^\s*url\s*=\s*(\S+)\s*$")
_GITHUB = re.compile(
    r"github\.com[:/]([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$"
)
_SLUG = re.compile(r"[^A-Za-z0-9._-]+")
_OWNER_NAME = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")


class DiscoveryError(ValueError):
    """The repository cannot be read safely; the message is safe to display."""


def _unreadable(_error: OSError) -> None:
    raise DiscoveryError("Repository discovery could not read a directory safely.")


def _subdirectories(directory: str, names: list[str]) -> list[str]:
    return sorted(
        name
        for name in names
        if name not in SKIP_DIRS and not (Path(directory) / name).is_symlink()
    )


def _regular(directory: str, names: list[str]) -> Iterator[Path]:
    for name in sorted(names):
        path = Path(directory) / name
        if not path.is_symlink() and path.is_file():
            yield path


def _walk(root: Path) -> Iterator[Path]:
    """Yield the regular files of ``root`` in a fixed order, at most ``MAX_FILES``."""
    if root.is_symlink() or not root.is_dir():
        raise DiscoveryError("The repository must be a directory and not a symlink.")
    count = 0
    for directory, directories, names in os.walk(
        root, followlinks=False, onerror=_unreadable
    ):
        directories[:] = _subdirectories(directory, directories)
        for path in _regular(directory, names):
            count += 1
            if count > MAX_FILES:
                raise DiscoveryError("Repository discovery exceeds the file limit.")
            yield path


def _text(path: Path) -> str:
    """The text of a file, empty when it is larger than ``MAX_FILE_BYTES``."""
    if path.stat().st_size > MAX_FILE_BYTES:
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


class _Collector:
    """Accumulates what the walk finds; every list is sorted at the end."""

    def __init__(self) -> None:
        self.charts: set[str] = set()
        self.library_charts: set[str] = set()
        self.kustomize_bases: set[str] = set()
        self.tiltfiles: set[str] = set()
        self.k3d_configs: set[str] = set()
        self.platform_roots: set[str] = set()
        self.rollouts: set[str] = set()
        self.analysis_templates: set[str] = set()
        self.image_policy_dirs: set[str] = set()
        self.rego_dirs: set[str] = set()
        self.pulumi_roots: set[str] = set()
        self.flag_files: dict[str, str] = {}

    def add(self, relative: str, path: Path) -> None:
        directory = _parent(relative)
        name = path.name
        if relative == RELEASE_SUFFIX or relative.endswith("/" + RELEASE_SUFFIX):
            self.platform_roots.add(_parent(_parent(_parent(relative))))
        self._flag(relative)
        if name == "Chart.yaml":
            self._chart(directory, path)
        elif name in KUSTOMIZE_NAMES:
            self.kustomize_bases.add(directory)
        elif name in PULUMI_NAMES:
            self.pulumi_roots.add(directory)
        elif name == "Tiltfile":
            self.tiltfiles.add(relative)
        elif path.suffix == ".rego":
            self.rego_dirs.add(directory)
        elif path.suffix in YAML_SUFFIXES:
            self._sniff(relative, directory, path)

    def _flag(self, relative: str) -> None:
        for environment in FLAG_ENVIRONMENTS:
            if relative == f"deploy/flags/{environment}.yaml":
                self.flag_files[environment] = relative

    def _chart(self, directory: str, path: Path) -> None:
        self.charts.add(directory)
        if _LIBRARY.search(_text(path)):
            self.library_charts.add(directory)

    def _sniff(self, relative: str, directory: str, path: Path) -> None:
        """Match ``kind`` and ``apiVersion`` inside each YAML document of the file.

        A document is the text between ``---`` lines, so an API group named in one
        document never classifies a kind of another. Items nested in a
        ``kind: List`` wrapper are not found.
        """
        for document in _DOCUMENT_SPLIT.split(_text(path)):
            self._sniff_document(relative, directory, document)

    def _sniff_document(self, relative: str, directory: str, text: str) -> None:
        kinds = set(_KIND.findall(text))
        apis = _API.findall(text)
        argo = _has_api(apis, "argoproj.io/")
        if argo and "Rollout" in kinds:
            self.rollouts.add(relative)
        if argo and kinds & {"AnalysisTemplate", "ClusterAnalysisTemplate"}:
            self.analysis_templates.add(relative)
        if "ClusterImagePolicy" in kinds and _has_api(apis, "policy.sigstore.dev/"):
            self.image_policy_dirs.add(directory)
        if _has_api(apis, "k3d.io/"):
            self.k3d_configs.add(relative)


def _has_api(apis: list[str], prefix: str) -> bool:
    return any(api.startswith(prefix) for api in apis)


def _parent(relative: str) -> str:
    """The directory of a repository-relative path, ``.`` for the root."""
    head, _, _ = relative.rpartition("/")
    return head or "."


def _collapse_nested(directories: set[str]) -> list[str]:
    """Keep only the directories that are not inside another listed directory."""
    kept = []
    for directory in sorted(directories):
        inside = any(
            other == "." or directory.startswith(other + "/") for other in kept
        )
        if not inside:
            kept.append(directory)
    return kept


def _deploy_dirs(root: Path) -> list[str]:
    found = []
    for name in DEPLOY_DIRS:
        path = root / "deploy" / name
        if path.is_dir() and not path.is_symlink():
            found.append(f"deploy/{name}")
    return found


def _read_makefile(root: Path) -> tuple[str | None, str]:
    """The relative name and text of the root Makefile, or ``(None, "")``."""
    for name in MAKEFILES:
        path = root / name
        if path.is_file() and not path.is_symlink():
            if path.stat().st_size > MAX_FILE_BYTES:
                raise DiscoveryError("Makefile exceeds discovery size limit.")
            return name, path.read_text(encoding="utf-8", errors="replace")
    return None, ""


def _outside_defines(text: str) -> str:
    """Return ``text`` without the lines of ``define`` ... ``endef`` blocks.

    A block is a variable body, not a set of rules, so a ``name:`` line inside it
    names no target. Blocks may nest.
    """
    depth = 0
    kept: list[str] = []
    for line in text.splitlines():
        word = line.split(None, 1)[0] if line.strip() else ""
        if word == "define":
            depth += 1
        elif word == "endef" and depth:
            depth -= 1
        elif not depth:
            kept.append(line)
    return "\n".join(kept)


def _make_map(text: str) -> dict[str, str | None]:
    """Each ``make.*`` key mapped to an existing target name, else ``None``.

    A key ``foo_bar`` matches the target ``foo-bar`` first and ``foo_bar`` second.
    The text is only read; Make is never executed and ``include`` is not followed.
    """
    rules = _MAKE_RULE.findall(_outside_defines(text))
    targets = {name for rule in rules for name in rule.split()}
    result: dict[str, str | None] = {}
    for key in MAKE_KEYS:
        candidates = (key.replace("_", "-"), key)
        result[key] = next((name for name in candidates if name in targets), None)
    return result


def discover(repo: str | Path) -> dict[str, Any]:
    """Return the discovery report of ``repo``; nothing is executed or written."""
    root = Path(repo)
    found = _Collector()
    for path in _walk(root):
        found.add(path.relative_to(root).as_posix(), path)
    makefile, text = _read_makefile(root)
    return {
        "charts": sorted(found.charts),
        "library_charts": sorted(found.library_charts),
        "kustomize_bases": sorted(found.kustomize_bases),
        "tiltfiles": sorted(found.tiltfiles),
        "k3d_configs": sorted(found.k3d_configs),
        "platform_roots": sorted(found.platform_roots),
        "deploy_dirs": _deploy_dirs(root),
        "rollouts": sorted(found.rollouts),
        "analysis_templates": sorted(found.analysis_templates),
        "image_policy_dirs": sorted(found.image_policy_dirs),
        "conftest_policy_dirs": _collapse_nested(found.rego_dirs),
        "flag_files": {k: found.flag_files[k] for k in sorted(found.flag_files)},
        "pulumi_roots": sorted(found.pulumi_roots),
        "makefile": makefile,
        "make": _make_map(text),
    }


def _origin_url(config: str) -> str | None:
    in_origin = False
    for line in config.splitlines():
        if line.startswith("["):
            in_origin = bool(_ORIGIN.match(line))
            continue
        match = _URL.match(line) if in_origin else None
        if match:
            return match.group(1)
    return None


def _git_slug(root: Path) -> str | None:
    config = root / ".git" / "config"
    if config.is_symlink() or not config.is_file():
        return None
    if config.stat().st_size > MAX_FILE_BYTES:
        return None
    url = _origin_url(config.read_text(encoding="utf-8", errors="replace"))
    match = _GITHUB.search(url) if url else None
    return f"{match.group(1)}/{match.group(2)}" if match else None


def project_identity(repo: str | Path, slug: str | None = None) -> tuple[str, str]:
    """The ``(name, owner/name)`` of the project, read from text only.

    The slug is, in order, the ``slug`` argument, the GitHub ``origin`` URL of
    ``.git/config`` and ``example/<directory name>`` (a placeholder that the
    maintainer corrects). The name is the directory name.
    """
    root = Path(repo).resolve()
    name = root.name or "repository"
    if slug is not None:
        if not _OWNER_NAME.fullmatch(slug):
            raise DiscoveryError("The repository slug must be owner/name.")
        return name[:160], slug
    detected = _git_slug(root)
    fallback = f"{DEFAULT_REPO_OWNER}/{_SLUG.sub('-', name).strip('-') or 'repository'}"
    return name[:160], detected or fallback


def default_sections() -> dict[str, Any]:
    """The shipped defaults of the keys discovery does not find."""
    return {
        "quality": {
            "max_trivy_high_critical": 0,
            "max_kube_linter_findings": 0,
            "max_policy_failures": 0,
            "required_gates": list(DEFAULT_GATES),
        },
        "scale": {"quick_max_lines": 200, "enterprise_min_services": 3},
        "platform_contract": DEFAULT_PLATFORM_CONTRACT,
        "contexts": {"local": ["k3d-*"], "main": [], "rehearsal": []},
        "models": dict(DEFAULT_MODELS),
        "versions": {},
    }


def _target_roots(report: dict[str, Any]) -> list[tuple[str, str]]:
    """The ``(kind, root)`` pairs of a report, in ``TARGET_ORDER`` then path order."""
    roots = {
        "helm": report["charts"],
        "kustomize": report["kustomize_bases"],
        "tilt": [_parent(path) for path in report["tiltfiles"]],
        "k3d": [_parent(path) for path in report["k3d_configs"]],
        "platform": report["platform_roots"],
        "pulumi": report["pulumi_roots"],
        "policy": report["image_policy_dirs"] + report["conftest_policy_dirs"],
    }
    return [(kind, root) for kind in TARGET_ORDER for root in sorted(set(roots[kind]))]


def _target_id(kind: str, root: str, taken: set[str]) -> str:
    slug = _SLUG.sub("-", root).strip("-.") if root != "." else ""
    base = f"{kind}-{slug}" if slug else kind
    base = base[:76].rstrip("-.")
    candidate, number = base, 1
    while candidate in taken:
        number += 1
        candidate = f"{base}-{number}"
    taken.add(candidate)
    return candidate


def _targets(report: dict[str, Any]) -> list[dict[str, str]]:
    taken: set[str] = set()
    targets = []
    for kind, root in _target_roots(report):
        targets.append(
            {"id": _target_id(kind, root, taken), "kind": kind, "root": root}
        )
    if len(targets) > MAX_TARGETS:
        raise DiscoveryError(f"More than {MAX_TARGETS} targets were discovered.")
    return targets


def build_profile(report: dict[str, Any], name: str, slug: str) -> dict[str, Any]:
    """The version 2 profile for a discovery report, as an ordered mapping.

    ``engines`` lists ``pulumi`` only when a Pulumi root exists. ``flags.files`` holds
    the flag files found; ``capabilities.flags`` is true only when both exist. A
    repository with no target gives an empty ``targets`` list, which the validator
    refuses (a profile needs at least one target).
    """
    profile: dict[str, Any] = {
        "schema_version": 2,
        "project": {"name": name, "repo": slug},
        "targets": _targets(report),
        "make": dict(report["make"]),
        "engines": ["pulumi"] if report["pulumi_roots"] else [],
    }
    profile.update(default_sections())
    if report["flag_files"]:
        profile["flags"] = {"files": dict(report["flag_files"])}
        both = all(env in report["flag_files"] for env in FLAG_ENVIRONMENTS)
        profile["capabilities"] = {"flags": both}
    return profile


# --- platform blocks (Story 8.23) --------------------------------------------------

PROFILE_FILE = ".claude/devops-sdlc.yml"
_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_PHASES = frozenset(component_catalog.PHASES)


def _read_profile_blocks(root: Path) -> dict[str, Any]:
    """The profile mapping, empty when the repository has no profile file."""
    path = root / PROFILE_FILE
    if (root / ".claude").is_symlink() or path.is_symlink() or not path.is_file():
        return {}
    if path.stat().st_size > MAX_FILE_BYTES:
        raise DiscoveryError("The profile exceeds the discovery size limit.")
    try:
        data = miniyaml.loads(path.read_text(encoding="utf-8", errors="replace"))
    except ValueError as error:
        raise DiscoveryError("The profile cannot be parsed.") from error
    if not isinstance(data, dict):
        raise DiscoveryError("The profile must be a mapping.")
    return data


def _safe(value: Any) -> str:
    """A name or id for display; anything else is shown as ``?``."""
    if (
        isinstance(value, str)
        and _SAFE_NAME.fullmatch(value)
        and redaction.redact(value) == value
    ):
        return value
    return "?"


def _catalog_rows(catalog: Path) -> tuple[str, list[Any]]:
    """The sha256 of the catalog file and its component rows."""
    try:
        raw = catalog.read_bytes()
        data = miniyaml.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as error:
        raise DiscoveryError("The component catalog cannot be read.") from error
    rows = data.get("components") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise DiscoveryError("The component catalog has no components list.")
    return hashlib.sha256(raw).hexdigest(), rows


def _row_matches(row: Any, files: list[str]) -> bool:
    globs = row.get("globs") if isinstance(row, dict) else None
    if not isinstance(globs, list):
        return False
    try:
        patterns = [component_catalog.glob_regex(g) for g in globs]
    except (TypeError, ValueError, AttributeError):
        return False
    return any(p.fullmatch(f) for p in patterns for f in files)


def _component_lines(root: Path, node: Any, catalog: Path) -> list[str]:
    phase = node.get("phase") if isinstance(node, dict) else None
    digest, rows = _catalog_rows(catalog)
    files = [path.relative_to(root).as_posix() for path in _walk(root)]
    matched = sum(_row_matches(row, files) for row in rows)
    known = isinstance(phase, str) and phase in _PHASES
    return [
        f"components: phase {phase if known else 'unset'}",
        f"components: catalog sha256 {digest}",
        f"components: {matched} matching components",
    ]


def _names(node: Any, key: str) -> list[str]:
    items = node if isinstance(node, list) else []
    found = (item.get(key) if isinstance(item, dict) else None for item in items)
    return sorted({_safe(name) for name in found})


def platform_blocks(repo: str | Path, catalog: str | Path | None = None) -> list[str]:
    """The lines of the ``components``, ``companions`` and ``mcp`` blocks of ``repo``.

    Nothing is printed for a block that the profile does not hold. A companion or a
    server is shown by its name or id only; its credential keys are never read.
    """
    root = Path(repo)
    profile = _read_profile_blocks(root)
    lines: list[str] = []
    if "components" in profile:
        path = Path(catalog) if catalog else component_catalog.CATALOG
        lines += _component_lines(root, profile["components"], path)
    companions = _names(profile.get("companions"), "name")
    if companions:
        lines.append(f"companions: {', '.join(companions)}")
    mcp = profile.get("mcp")
    servers = _names(mcp.get("servers") if isinstance(mcp, dict) else None, "id")
    if servers:
        lines.append(f"mcp: {', '.join(servers)}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the platform discovery lines.")
    parser.add_argument("--repo", default=".", help="repository root")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if not Path(args.repo).is_dir():
        print(f"error: {args.repo} is not a directory", file=sys.stderr)
        return 2
    repo = Path(args.repo)
    for linked in (repo / ".claude", repo / PROFILE_FILE):
        if linked.is_symlink():
            name = linked.relative_to(repo).as_posix()
            print(f"note: {name} is a symlink and is ignored", file=sys.stderr)
    try:
        for line in platform_blocks(args.repo):
            print(line)
    except (DiscoveryError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
