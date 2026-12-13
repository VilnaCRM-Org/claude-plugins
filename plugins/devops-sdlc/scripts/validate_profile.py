"""Validate the YAML profile ``.claude/devops-sdlc.yml`` (schema version 2).

Story 1.5 covers the core schema and the model routing: unknown and missing
keys, the tighten-only ``quality.*`` and ``scale.*`` values, bare ``make.*``
target names, exact ``versions`` with a resolution date, the context lists, the
engine list, unique target ids and the ``models.*`` patterns. Story 1.16 adds
the rollout, bootstrap, hosting scope, wait, platform repository, flag file,
local registry and business guardrail rules. ``observability`` and
``verification`` are known keys without value rules.

Exit 0 prints ``VALID``. Exit 1 prints one ``VIOLATION: <key>: <reason>`` line
for each finding. ``load_profile()`` returns the parsed profile or raises
``ProfileError`` carrying the findings, for the other scripts of the plugin.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402

__all__ = ["ProfileError", "load_profile", "main", "validate"]

PROFILE_PATH = ".claude/devops-sdlc.yml"
SCHEMA_VERSION = 2

REQUIRED_KEYS = frozenset(
    {
        "schema_version",
        "project",
        "targets",
        "make",
        "quality",
        "scale",
        "platform_contract",
        "contexts",
        "engines",
        "models",
        "versions",
    }
)
# Optional top-level keys; ``observability`` and ``verification`` have no value rules.
OPTIONAL_KEYS = frozenset(
    {
        "platform_repo",
        "org_app",
        "observability",
        "flags",
        "images",
        "rollout",
        "wait",
        "hosting_scope",
        "verification",
        "bootstrap",
        "capabilities",
        "versions_unverified",
    }
)
TARGET_KINDS = frozenset(
    {"helm", "kustomize", "tilt", "k3d", "platform", "pulumi", "policy"}
)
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
QUALITY_CEILINGS = {
    "max_trivy_high_critical": 0,
    "max_kube_linter_findings": 0,
    "max_policy_failures": 0,
}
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
SCALE_CEILINGS = {"quick_max_lines": 200, "enterprise_min_services": 3}
SCALE_LISTS = (
    "service_roots",
    "migration_globs",
    "hosting_globs",
    "protected_globs",
    "shared_globs",
)
CONTEXT_LISTS = ("local", "main", "rehearsal")
READ_ONLY_CONTEXTS = ("main", "rehearsal")
ENGINES = frozenset({"pulumi"})
MODEL_PATTERNS = {
    "review": "claude-opus-",
    "judge": "claude-opus-",
    "plan": "claude-sonnet-",
    "implement": "claude-sonnet-",
}

ROLLOUT_FLOORS = {"soak_seconds": 1800, "min_requests": 5000}
ROLLOUT_CEILINGS = {"max_error_ratio": 0.001, "max_p95_seconds": 0.3}
COMPARATORS = frozenset({"min", "max"})
FLAG_ENVIRONMENTS = ("test", "prod")
GUARDRAIL_KEY = "rollout.business_guardrails"
GUARDRAIL_FIELDS = frozenset({"name", "query", "comparator", "threshold"})
APPROVAL_FIELDS = ("approved_by", "approval_ref")

_TARGET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
_MAKE_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_REPO = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
_EXACT_VERSION = re.compile(r"v?[0-9]+(?:\.[0-9]+)*(?:[-+][0-9A-Za-z.+-]+)?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ARTIFACT_NAME = re.compile(r"[A-Za-z0-9._-]+")
_PROVIDER_PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*")

Finding = tuple[str, str]


class ProfileError(ValueError):
    """The profile is unreadable or breaks a rule; ``findings`` lists each one."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__("; ".join(f"{key}: {reason}" for key, reason in findings))
        self.findings = findings


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _add(out: list[Finding], path: str, reason: str) -> None:
    out.append((path or "profile", reason))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_relative(value: str) -> bool:
    parts = value.replace("\\", "/").split("/")
    return not value.startswith(("/", "~")) and ".." not in parts and "\\" not in value


def _check_mapping(
    node: Any,
    path: str,
    required: frozenset[str] | set[str],
    optional: frozenset[str] | set[str],
    out: list[Finding],
) -> bool:
    """Report unknown and missing keys; return whether ``node`` is a mapping."""
    if not isinstance(node, dict):
        _add(out, path, "must be a mapping")
        return False
    for key in node:
        if key not in required and key not in optional:
            _add(out, _join(path, key), "unknown key")
    for key in sorted(required - node.keys()):
        _add(out, _join(path, key), "missing required key")
    return True


def _check_text_list(node: Any, path: str, out: list[Finding]) -> list[str] | None:
    if not isinstance(node, list) or not all(_is_text(item) for item in node):
        _add(out, path, "must be a list of non-empty strings")
        return None
    return node


def _check_ceiling(node: dict, path: str, key: str, ceiling: int, out: list[Finding]):
    """A tighten-only integer: a higher value than the gate is looser."""
    if key not in node:
        return
    value = node[key]
    if not _is_int(value) or value < 0:
        _add(out, _join(path, key), "must be a non-negative integer")
    elif value > ceiling:
        _add(out, _join(path, key), f"looser than the gate (maximum {ceiling})")


def _check_schema_version(node: Any, out: list[Finding]) -> None:
    if not _is_int(node) or node != SCHEMA_VERSION:
        _add(out, "schema_version", f"must be the integer {SCHEMA_VERSION}")


def _check_project(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "project", {"name", "repo"}, set(), out):
        return
    if "name" in node and (not _is_text(node["name"]) or len(node["name"]) > 160):
        _add(out, "project.name", "must be a non-empty string of at most 160 chars")
    repo = node.get("repo")
    if "repo" in node and not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        _add(out, "project.repo", "must be owner/name")


def _check_target_id(node: dict, path: str, seen: set[str], out: list[Finding]):
    if "id" not in node:
        return
    target_id = node["id"]
    if not (isinstance(target_id, str) and _TARGET_ID.fullmatch(target_id)):
        _add(out, f"{path}.id", "must be 1-80 letters, digits, dots, _ or -")
    elif target_id in seen:
        _add(out, f"{path}.id", f"duplicate target id {target_id}")
    else:
        seen.add(target_id)


def _check_target(node: Any, path: str, seen: set[str], out: list[Finding]) -> None:
    if not _check_mapping(node, path, {"id", "kind", "root"}, set(), out):
        return
    _check_target_id(node, path, seen, out)
    if "kind" in node and node["kind"] not in TARGET_KINDS:
        _add(out, f"{path}.kind", f"unknown kind, one of {sorted(TARGET_KINDS)}")
    root = node.get("root")
    if "root" in node and not (isinstance(root, str) and root and _safe_relative(root)):
        _add(out, f"{path}.root", "must be a repository-relative path")


def _check_targets(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, list) or not 1 <= len(node) <= 100:
        _add(out, "targets", "must be a list of 1 to 100 targets")
        return
    seen: set[str] = set()
    for index, item in enumerate(node):
        _check_target(item, f"targets[{index}]", seen, out)


def _check_make_value(key: str, value: Any, out: list[Finding]) -> None:
    """``null`` is a capability that is absent; anything else is a bare target."""
    path = f"make.{key}"
    if value is None:
        return
    if not isinstance(value, str):
        _add(out, path, "must be a target name or null")
    elif "/" in value or "\\" in value:
        _add(out, path, "path separator in a make target name")
    elif not _MAKE_TARGET.fullmatch(value):
        _add(out, path, "not a bare target name (a raw command is refused)")


def _check_make(node: Any, out: list[Finding]) -> None:
    if _check_mapping(node, "make", set(MAKE_KEYS), set(), out):
        for key in MAKE_KEYS:
            if key in node:
                _check_make_value(key, node[key], out)


def _check_gates(node: dict, out: list[Finding]) -> None:
    gates = _check_text_list(node["required_gates"], "quality.required_gates", out)
    if gates is not None:
        for gate in DEFAULT_GATES:
            if gate not in gates:
                reason = f"looser than the gate: {gate} is required"
                _add(out, "quality.required_gates", reason)


def _check_quality(node: Any, out: list[Finding]) -> None:
    keys = {*QUALITY_CEILINGS, "required_gates"}
    if not _check_mapping(node, "quality", keys, set(), out):
        return
    for key, ceiling in QUALITY_CEILINGS.items():
        _check_ceiling(node, "quality", key, ceiling, out)
    if "required_gates" in node:
        _check_gates(node, out)


def _check_scale(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "scale", set(SCALE_CEILINGS), set(SCALE_LISTS), out):
        return
    for key, ceiling in SCALE_CEILINGS.items():
        _check_ceiling(node, "scale", key, ceiling, out)
    for key in SCALE_LISTS:
        if key in node:
            _check_text_list(node[key], f"scale.{key}", out)


def _check_platform_contract(node: Any, out: list[Finding]) -> None:
    if not (isinstance(node, str) and node and _safe_relative(node)):
        _add(out, "platform_contract", "must be a repository-relative path")


def _context_entry(entry: Any) -> tuple[str, bool] | None:
    """Return ``(name, writable)`` for a context entry, or ``None`` if malformed."""
    if _is_text(entry):
        return entry, False
    if isinstance(entry, dict) and set(entry) <= {"name", "writable"}:
        if _is_text(entry.get("name")):
            return entry["name"], entry.get("writable", False) is not False
    return None


def _check_context_list(
    name: str, node: Any, seen: dict[str, str], out: list[Finding]
) -> None:
    path = f"contexts.{name}"
    if not isinstance(node, list):
        _add(out, path, "must be a list of context names")
        return
    names: set[str] = set()
    for entry in node:
        parsed = _context_entry(entry)
        if parsed is None:
            _add(out, path, "entry must be a name or a {name, writable} mapping")
            continue
        context, writable = parsed
        if context in names:
            _add(out, path, f"context {context} is listed twice")
        names.add(context)
        if writable and name in READ_ONLY_CONTEXTS:
            _add(out, path, f"context {context} is marked writable")
        if seen.setdefault(context, name) != name:
            _add(out, path, f"context {context} is also in {seen[context]}")


def _check_contexts(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "contexts", set(CONTEXT_LISTS), set(), out):
        return
    seen: dict[str, str] = {}
    for name in CONTEXT_LISTS:
        if name in node:
            _check_context_list(name, node[name], seen, out)
    _check_local_patterns(seen, out)


def _check_local_patterns(seen: dict[str, str], out: list[Finding]) -> None:
    """A local name that is a pattern must not match a main or rehearsal context."""
    for local, list_name in seen.items():
        if list_name != "local":
            continue
        for other, other_list in seen.items():
            if other_list != "local" and fnmatch.fnmatchcase(other, local):
                _add(
                    out,
                    "contexts.local",
                    f"local pattern {local} matches {other_list} context {other}",
                )


def _check_engines(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, list):
        _add(out, "engines", "must be a list of engine names")
        return
    for position, engine in enumerate(node):
        if engine not in ENGINES:
            _add(out, "engines", f"unknown engine {engine!r}, only pulumi is known")
        elif engine in node[:position]:
            _add(out, "engines", f"engine {engine!r} is listed twice")


def _check_models(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "models", set(MODEL_PATTERNS), set(), out):
        return
    for key, prefix in MODEL_PATTERNS.items():
        value = node.get(key)
        if key in node and not (isinstance(value, str) and value.startswith(prefix)):
            _add(out, f"models.{key}", f"must match ^{prefix}")


def _valid_date(value: Any) -> bool:
    if not (isinstance(value, str) and _DATE.fullmatch(value)):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _version_reason(value: Any) -> str | None:
    if not isinstance(value, str):
        return "must be a quoted exact version string"
    if value.strip().lower() == "latest":
        return "floating version latest"
    if not _EXACT_VERSION.fullmatch(value):
        return "floating or inexact version (no *, ^, ~, >= or ranges)"
    return None


def _check_version_entry(name: str, entry: Any, out: list[Finding]) -> None:
    path = f"versions.{name}"
    if not _check_mapping(entry, path, set(), {"version", "date", "source"}, out):
        return
    reason = (
        _version_reason(entry["version"]) if "version" in entry else "missing version"
    )
    if reason is not None:
        _add(out, f"{path}.version", reason)
    if "date" not in entry:
        _add(out, f"{path}.date", "missing resolution date")
    elif not _valid_date(entry["date"]):
        _add(out, f"{path}.date", "resolution date must be YYYY-MM-DD")
    if "source" in entry and not _is_text(entry["source"]):
        _add(out, f"{path}.source", "must be a non-empty string")


def _check_versions(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, dict):
        _add(out, "versions", "must be a mapping")
        return
    for name, entry in node.items():
        _check_version_entry(name, entry, out)


def _check_versions_unverified(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, list) or not all(_is_text(name) for name in node):
        _add(out, "versions_unverified", "must be a list of tool names")
    elif len(set(node)) != len(node):
        _add(out, "versions_unverified", "must not repeat a tool name")


_SECTION_CHECKS = {
    "schema_version": _check_schema_version,
    "project": _check_project,
    "targets": _check_targets,
    "make": _check_make,
    "quality": _check_quality,
    "scale": _check_scale,
    "platform_contract": _check_platform_contract,
    "contexts": _check_contexts,
    "engines": _check_engines,
    "models": _check_models,
    "versions": _check_versions,
    "versions_unverified": _check_versions_unverified,
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_rollout_floor(node: dict, key: str, floor: int, out: list[Finding]):
    """A tighten-only integer: a lower soak or traffic minimum is looser."""
    value = node[key]
    if not _is_int(value) or value < 0:
        _add(out, f"rollout.{key}", "must be a non-negative integer")
    elif value < floor:
        _add(out, f"rollout.{key}", f"looser than the default (minimum {floor})")


def _check_rollout_ceiling(node: dict, key: str, top: float, out: list[Finding]):
    """A tighten-only number: a higher ratio or latency maximum is looser."""
    value = node[key]
    if not _is_number(value) or value < 0:
        _add(out, f"rollout.{key}", "must be a non-negative number")
    elif value > top:
        _add(out, f"rollout.{key}", f"looser than the default (maximum {top})")


def _guardrail_reason(entry: Any) -> str | None:
    """Return why one guardrail entry is wrong, or ``None`` when it is sound."""
    if not isinstance(entry, dict) or set(entry) != GUARDRAIL_FIELDS:
        return "entry must hold exactly name, query, comparator and threshold"
    checks = (
        (_is_text(entry["name"]), "name must be a non-empty string"),
        (_has_placeholders(entry["query"]), "query must contain {service} and {env}"),
        (entry["comparator"] in COMPARATORS, "comparator must be min or max"),
        (_is_number(entry["threshold"]), "threshold must be a number"),
    )
    return next((reason for ok, reason in checks if not ok), None)


def _has_placeholders(query: Any) -> bool:
    return isinstance(query, str) and "{service}" in query and "{env}" in query


def _check_guardrails(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, list):
        _add(out, GUARDRAIL_KEY, "must be a list")
        return
    seen: set[str] = set()
    for index, entry in enumerate(node):
        reason = _guardrail_reason(entry)
        if reason is None and entry["name"] in seen:
            reason = f"duplicate name {entry['name']}"
        if reason is not None:
            _add(out, GUARDRAIL_KEY, f"[{index}] {reason}")
        else:
            seen.add(entry["name"])


def _check_rollout(node: Any, out: list[Finding]) -> None:
    keys = {*ROLLOUT_FLOORS, *ROLLOUT_CEILINGS, "business_guardrails"}
    if not _check_mapping(node, "rollout", set(), keys, out):
        return
    for key, floor in ROLLOUT_FLOORS.items():
        if key in node:
            _check_rollout_floor(node, key, floor, out)
    for key, top in ROLLOUT_CEILINGS.items():
        if key in node:
            _check_rollout_ceiling(node, key, top, out)
    if "business_guardrails" in node:
        _check_guardrails(node["business_guardrails"], out)


def _check_wait_value(node: dict, key: str, low: int, high: int, out: list[Finding]):
    if key in node and not (_is_int(node[key]) and low <= node[key] <= high):
        _add(out, f"wait.{key}", f"must be an integer from {low} to {high}")


def _check_wait(node: Any, out: list[Finding]) -> None:
    if _check_mapping(node, "wait", set(), {"interval_seconds", "polls"}, out):
        _check_wait_value(node, "interval_seconds", 60, 600, out)
        _check_wait_value(node, "polls", 1, 6, out)


def _local_host(host: str) -> bool:
    return (
        host == "localhost"
        or host.endswith(".localhost")
        or (host.startswith("k3d-") and "." not in host)
    )


def _local_registry_reason(value: Any) -> str | None:
    if not (isinstance(value, str) and value):
        return "must be a non-empty pattern"
    if not value.startswith(("k3d-", "localhost", "*.localhost")):
        return "must start with k3d-, localhost or *.localhost"
    if not _local_host(value.split("/", 1)[0].split(":", 1)[0]):
        return "names a registry other than the local one"
    return None


def _check_images(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "images", set(), {"local_registry_pattern"}, out):
        return
    if "local_registry_pattern" in node:
        reason = _local_registry_reason(node["local_registry_pattern"])
        if reason is not None:
            _add(out, "images.local_registry_pattern", reason)


def _check_approval(node: dict, path: str, out: list[Finding]) -> None:
    for key in APPROVAL_FIELDS:
        if key in node and not _is_text(node[key]):
            _add(out, f"{path}.{key}", "must be a non-empty string")


def _check_extra_allow_entry(entry: Any, path: str, out: list[Finding]) -> None:
    required = {"prefix", *APPROVAL_FIELDS}
    if not _check_mapping(entry, path, required, set(), out):
        return
    prefix = entry.get("prefix")
    if "prefix" in entry and not (
        isinstance(prefix, str) and _PROVIDER_PREFIX.fullmatch(prefix)
    ):
        _add(out, f"{path}.prefix", "must be a resource-type prefix, no wildcard")
    _check_approval(entry, path, out)


def _check_preview_artifact(node: dict, profile: dict, out: list[Finding]) -> None:
    engines = profile.get("engines")
    if "preview_artifact" not in node or not isinstance(engines, list):
        return
    value = node["preview_artifact"]
    if "pulumi" in engines and not (
        isinstance(value, str) and _ARTIFACT_NAME.fullmatch(value) and ".." not in value
    ):
        _add(out, "hosting_scope.preview_artifact", "must be a bare artifact name")


def _check_hosting_scope(node: Any, profile: dict, out: list[Finding]) -> None:
    keys = {"preview_artifact", "extra_allow"}
    if not _check_mapping(node, "hosting_scope", set(), keys, out):
        return
    _check_preview_artifact(node, profile, out)
    if "extra_allow" not in node:
        return
    if not isinstance(node["extra_allow"], list):
        _add(out, "hosting_scope.extra_allow", "must be a list")
        return
    for index, entry in enumerate(node["extra_allow"]):
        _check_extra_allow_entry(entry, f"hosting_scope.extra_allow[{index}]", out)


def _check_platform_repo(profile: dict, out: list[Finding]) -> None:
    repo = profile.get("platform_repo")
    if "platform_repo" in profile and not (
        isinstance(repo, str) and _REPO.fullmatch(repo)
    ):
        _add(out, "platform_repo", "must be owner/name")
    if "org_app" in profile and not _is_text(profile["org_app"]):
        _add(out, "org_app", "must be a non-empty string")
    if "platform_repo" in profile and "org_app" not in profile:
        _add(out, "org_app", "required when platform_repo is set")


def _flag_path_reason(files: dict, env: str, out: list[Finding]) -> None:
    value = files[env]
    if not (isinstance(value, str) and value and _safe_relative(value)):
        _add(out, f"flags.files.{env}", "must be a repository-relative path")


def _check_flags(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "flags", set(), {"files"}, out) or "files" not in node:
        return
    files = node["files"]
    if _check_mapping(files, "flags.files", set(), set(FLAG_ENVIRONMENTS), out):
        for env in FLAG_ENVIRONMENTS:
            if env in files:
                _flag_path_reason(files, env, out)


def _flag_files(profile: dict) -> dict:
    flags = profile.get("flags")
    files = flags.get("files") if isinstance(flags, dict) else None
    return files if isinstance(files, dict) else {}


def _check_capabilities(node: Any, profile: dict, out: list[Finding]) -> None:
    if not isinstance(node, dict):
        _add(out, "capabilities", "must be a mapping")
        return
    for key, value in node.items():
        if not isinstance(value, bool):
            _add(out, f"capabilities.{key}", "must be true or false")
    files = _flag_files(profile)
    if node.get("flags") is True and not all(
        _is_text(files.get(env)) for env in FLAG_ENVIRONMENTS
    ):
        _add(out, "capabilities.flags", "true needs flags.files.test and .prod")


def _read_contract(profile: dict, repo: str | Path) -> dict | None:
    path = profile.get("platform_contract")
    if not (isinstance(path, str) and path and _safe_relative(path)):
        return None
    try:
        doc = miniyaml.loads((Path(repo) / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _check_bootstrap_contract(
    node: dict, profile: dict, repo: str | Path, out: list[Finding]
) -> None:
    contract = _read_contract(profile, repo)
    if contract is None:
        _add(out, "bootstrap", "platform contract unreadable")
        return
    stack = contract.get("stack")
    if isinstance(stack, dict) and stack.get("status") == "available":
        _add(out, "bootstrap", "forbidden: stack.status is available")
    ceiling, version = (
        node.get("contract_version_ceiling"),
        contract.get("contract_version"),
    )
    if isinstance(ceiling, int) and isinstance(version, int) and version > ceiling:
        _add(out, "bootstrap.contract_version_ceiling", "below the contract_version")


def _check_bootstrap_repositories(node: dict, profile: dict, out: list[Finding]):
    repos = node.get("repositories")
    project = profile.get("project")
    current = project.get("repo") if isinstance(project, dict) else None
    if "repositories" not in node:
        return
    if not (isinstance(repos, list) and repos and all(_is_text(r) for r in repos)):
        _add(out, "bootstrap.repositories", "must name the repositories")
    elif current not in repos:
        _add(out, "bootstrap.repositories", "the current repository is not listed")


def _check_bootstrap_scope(node: dict, profile: dict, today: date, out: list[Finding]):
    if "waive" in node and node["waive"] != ["R3"]:
        _add(out, "bootstrap.waive", "only gate R3 can be waived")
    _check_bootstrap_repositories(node, profile, out)
    until = node.get("until")
    if "until" not in node:
        return
    if not (isinstance(until, str) and _valid_date(until)):
        _add(out, "bootstrap.until", "must be a YYYY-MM-DD date")
    elif date.fromisoformat(until) < today:
        _add(out, "bootstrap.until", "expired")


def _check_bootstrap(
    node: Any, profile: dict, repo: str | Path, today: date, out: list[Finding]
) -> None:
    if node is None:
        return
    required = {"waive", "repositories", "until", *APPROVAL_FIELDS}
    if not _check_mapping(
        node, "bootstrap", required, {"contract_version_ceiling"}, out
    ):
        return
    _check_bootstrap_scope(node, profile, today, out)
    _check_approval(node, "bootstrap", out)
    ceiling = node.get("contract_version_ceiling", 1)
    if not _is_int(ceiling) or ceiling < 1:
        _add(out, "bootstrap.contract_version_ceiling", "must be a positive integer")
    make = profile.get("make")
    if isinstance(make, dict) and make.get("stack_test") is not None:
        _add(out, "bootstrap", "forbidden: make.stack_test is set")
    _check_bootstrap_contract(node, profile, repo, out)


def _check_rules_of_story_1_16(
    profile: dict, repo: str | Path, today: date, out: list[Finding]
) -> None:
    simple = {
        "rollout": _check_rollout,
        "wait": _check_wait,
        "images": _check_images,
        "flags": _check_flags,
    }
    for key, check in simple.items():
        if key in profile:
            check(profile[key], out)
    if "hosting_scope" in profile:
        _check_hosting_scope(profile["hosting_scope"], profile, out)
    if "capabilities" in profile:
        _check_capabilities(profile["capabilities"], profile, out)
    _check_platform_repo(profile, out)
    if "bootstrap" in profile:
        _check_bootstrap(profile["bootstrap"], profile, repo, today, out)


def validate(
    profile: Any, repo: str | Path = ".", today: date | None = None
) -> list[Finding]:
    """Return every finding of a parsed profile, in a fixed order.

    ``repo`` locates the platform contract that a ``bootstrap`` entry is checked
    against and ``today`` (default: the current date) dates its expiry.
    """
    out: list[Finding] = []
    if not _check_mapping(profile, "", REQUIRED_KEYS, OPTIONAL_KEYS, out):
        return out
    for key, check in _SECTION_CHECKS.items():
        if key in profile:
            check(profile[key], out)
    _check_rules_of_story_1_16(profile, repo, today or date.today(), out)
    return out


def load_profile(
    path: str | Path | None = None,
    repo: str | Path = ".",
    today: date | None = None,
) -> dict:
    """Read, parse and validate a profile; raise ``ProfileError`` on any finding.

    ``today`` dates the expiry of a ``bootstrap`` entry (default: the clock).
    """
    target = Path(path) if path else Path(repo) / PROFILE_PATH
    try:
        profile = miniyaml.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise ProfileError([("profile", f"cannot read: {reason}")]) from exc
    findings = validate(profile, repo, today)
    if findings:
        raise ProfileError(findings)
    return profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the devops-sdlc profile.")
    parser.add_argument("--profile", help=f"profile file (default {PROFILE_PATH})")
    parser.add_argument("--repo", default=".", help="repository root")
    args = parser.parse_args(argv)
    try:
        load_profile(args.profile, args.repo)
    except ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}")
        return 1
    print("VALID")
    return 0


if __name__ == "__main__":
    sys.exit(main())
