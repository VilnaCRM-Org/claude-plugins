"""Validate the YAML profile ``.claude/devops-sdlc.yml`` (schema version 2).

Story 1.5 covers the core schema and the model routing: unknown and missing
keys, the tighten-only ``quality.*`` and ``scale.*`` values, bare ``make.*``
target names, exact ``versions`` with a resolution date, the context lists, the
engine list, unique target ids and the ``models.*`` patterns. Story 1.16 adds
the rollout, bootstrap, hosting scope, wait, platform repository, flag file,
local registry and business guardrail rules. ``observability`` and
``verification`` are known keys without value rules. Story 8.3 adds the Epic 8
rules: ``quality.crd_families``, ``conditional_gates`` and ``max_qa_minutes``,
the ``components``, ``drills``, ``cost`` and ``runner`` blocks and five more
optional ``make.*`` keys. Story 8.4 adds the ``companions``, ``best_practices``
and ``mcp`` blocks: a pinned companion list, a best-practice catalog reference
with no waiver, and MCP server declarations that hold variable names only.

Exit 0 prints ``VALID``. Exit 1 prints one ``VIOLATION: <key>: <reason>`` line
for each finding. ``load_profile()`` returns the parsed profile or raises
``ProfileError`` carrying the findings, for the other scripts of the plugin.
"""

from __future__ import annotations

import argparse
import fnmatch
import math
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
import secret_shapes  # noqa: E402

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
        "components",
        "drills",
        "cost",
        "runner",
        "companions",
        "best_practices",
        "mcp",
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
# Epic 8 make keys: optional, so a version 2 profile of an earlier story stays valid.
EXTRA_MAKE_KEYS = (
    "host_static",
    "addon_proof",
    "datatier_proof",
    "pipeline_proof",
    "drill_evidence",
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
DEFAULT_CRD_FAMILIES = (
    "rollouts",
    "gateway-api",
    "servicemonitor",
    "prometheusrule",
    "clusterimagepolicy",
    "cloudnativepg",
    "sealedsecret",
    "argo-cd",
    "cert-manager",
    "system-upgrade-controller",
    "victoria-metrics-operator",
    "perses",
)
CRD_FAMILY_FIELDS = frozenset({"name", "group", "kinds", "schema_dir", "date"})
DEFAULT_CONDITIONAL_GATES = ("G7-host", "R5", "R5-cluster", "R6", "R7", "DE")
MAX_QA_MINUTES = 150
PHASES = ("P0", "P1", "P2", "P3", "P4")
DRILL_NAMES = (
    "pitr-restore",
    "node-loss",
    "etcd-restore",
    "state-export-restore",
    "destroy-and-recreate",
    "full-rebuild",
)
DRILL_RECORD_FIELDS = frozenset({"artifact", "max_age_days", "required_from"})
# The org plan runs the point-in-time restore drill weekly from phase P3.
PITR_WEEKLY_PHASE = "P3"
PITR_WEEKLY_MAX_AGE_DAYS = 7
COST_CAP_USD = 125
PRICE_FIELDS = ("server_price_eur", "second_region_fee_eur", "usd_per_eur")
ZERO_PRICE_FIELDS = ("second_region_fee_eur",)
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
_CATALOG_ID = re.compile(r"C-(?:0[1-9]|[12][0-9]|3[0-7])")
_PROVIDER_PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_TREE_HASH = re.compile(r"[0-9a-f]{64}")
_HTTPS_SOURCE = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/[^\s@]+")
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
_TOKEN_PREFIX = re.compile(
    r"(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}|glpat-[A-Za-z0-9_-]{16,}|xox[abprs]-[A-Za-z0-9-]{10,}"
)
_CREDENTIAL_FILE = re.compile(
    r"(?i)(?:^|[/\\~])[^/\\]*(?:\.(?:json|pem|key|crt|p12|pfx|kubeconfig|env|ya?ml)|kubeconfig|credentials?|id_rsa)$"
)

Finding = tuple[str, str]


class ProfileError(ValueError):
    """The profile is unreadable or breaks a rule; ``findings`` lists each one."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__("; ".join(f"{key}: {reason}" for key, reason in findings))
        self.findings = findings


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _mask_path(path: str) -> str:
    """Replace each path segment that looks like a credential (a mapping key)."""
    parts = re.split(r"([.\[\]])", path)
    return "".join(
        secret_shapes.MARKER if _literal_secret(part) else part for part in parts
    )


def _add(out: list[Finding], path: str, reason: str) -> None:
    out.append((_mask_path(path) or "profile", reason))


def _is_member(value: Any, allowed: frozenset[str]) -> bool:
    """Membership of a string; any other YAML value, a list included, is no member."""
    return isinstance(value, str) and value in allowed


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_relative(value: str) -> bool:
    parts = value.replace("\\", "/").split("/")
    return (
        not value.startswith(("/", "~"))
        and ".." not in parts
        and "\\" not in value
        and re.match(r"[A-Za-z]:", value) is None
    )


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
    if "kind" in node and not _is_member(node["kind"], TARGET_KINDS):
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
    if _check_mapping(node, "make", set(MAKE_KEYS), set(EXTRA_MAKE_KEYS), out):
        for key in (*MAKE_KEYS, *EXTRA_MAKE_KEYS):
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
    extra = {"crd_families", "conditional_gates", "max_qa_minutes"}
    if not _check_mapping(node, "quality", keys, extra, out):
        return
    for key, ceiling in QUALITY_CEILINGS.items():
        _check_ceiling(node, "quality", key, ceiling, out)
    if "required_gates" in node:
        _check_gates(node, out)
    _check_epic8_quality(node, out)


def _check_epic8_quality(node: dict, out: list[Finding]) -> None:
    """The Epic 8 ``quality`` keys: CRD families, conditional gates, QA minutes."""
    _check_ceiling(node, "quality", "max_qa_minutes", MAX_QA_MINUTES, out)
    if node.get("max_qa_minutes") == 0:
        _add(out, "quality.max_qa_minutes", "must be a positive integer")
    if "conditional_gates" in node:
        _check_conditional_gates(node["conditional_gates"], out)
    if "crd_families" in node:
        _check_crd_families(node["crd_families"], out)


def _check_conditional_gates(node: Any, out: list[Finding]) -> None:
    path = "quality.conditional_gates"
    gates = _check_text_list(node, path, out)
    if gates is None:
        return
    for gate in DEFAULT_CONDITIONAL_GATES:
        if gate not in gates:
            _add(out, path, f"looser than the gate: {gate} is required")
    if len(set(gates)) != len(gates):
        _add(out, path, "lists a gate twice")


def _text_list_ok(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(map(_is_text, value))


def _rel_path_ok(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and _safe_relative(value)


def _family_reason(entry: Any) -> str | None:
    """Return why one CRD family entry is wrong, or ``None`` when it is sound."""
    if not isinstance(entry, dict) or set(entry) != CRD_FAMILY_FIELDS:
        return "entry must hold exactly name, group, kinds, schema_dir and date"
    checks = (
        (_is_text(entry["name"]), "name must be a non-empty string"),
        (_is_text(entry["group"]), "group must be a non-empty string"),
        (_text_list_ok(entry["kinds"]), "kinds must list kind names"),
        (_rel_path_ok(entry["schema_dir"]), "schema_dir must be a relative path"),
        (_valid_date(entry["date"]), "date must be a YYYY-MM-DD resolution date"),
    )
    return next((reason for ok, reason in checks if not ok), None)


def _check_crd_families(node: Any, out: list[Finding]) -> None:
    path = "quality.crd_families"
    if not isinstance(node, list):
        _add(out, path, "must be a list")
        return
    names: set[Any] = set()
    for index, entry in enumerate(node):
        reason = _family_reason(entry)
        if reason is not None:
            _add(out, f"{path}[{index}]", reason)
        elif entry["name"] in names:
            _add(out, f"{path}[{index}]", f"family {entry['name']} is listed twice")
        else:
            names.add(entry["name"])
    for family in DEFAULT_CRD_FAMILIES:
        if family not in names:
            _add(
                out, path, f"looser than the gate: default family {family} is required"
            )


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
        if not _is_member(engine, ENGINES):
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
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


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


def _glob_reason(value: Any) -> str | None:
    """Return why a path glob does not compile, or ``None`` when it does."""
    if not (isinstance(value, str) and value.strip() and "\x00" not in value):
        return "must be a non-empty glob"
    if not _safe_relative(value):
        return "must be a repository-relative glob"
    bare = re.sub(r"\[!?\]?[^\]]*\]", "", value)
    braces = re.sub(r"\{[^{}]*\}", "", value)
    if "[" in bare or "{" in braces:
        return "glob does not compile (unbalanced bracket or brace)"
    return None


def _check_components_paths(node: dict, out: list[Finding]) -> None:
    decisions = node.get("decisions")
    if "decisions" in node and not (
        isinstance(decisions, list) and all(map(_rel_path_ok, decisions))
    ):
        _add(out, "components.decisions", "must be repository-relative paths")
    if "org_ids_file" in node and not _rel_path_ok(node["org_ids_file"]):
        _add(out, "components.org_ids_file", "must be a path inside the repository")


def _check_components(node: Any, out: list[Finding]) -> None:
    keys = {"phase", "decisions", "org_ids_file", "non_component_globs"}
    if not _check_mapping(node, "components", set(), keys, out):
        return
    if "phase" in node and node["phase"] not in PHASES:
        _add(out, "components.phase", f"must be one of {', '.join(PHASES)}")
    _check_components_paths(node, out)
    globs = node.get("non_component_globs", [])
    if not isinstance(globs, list):
        _add(out, "components.non_component_globs", "must be a list of globs")
        return
    for glob in globs:
        reason = _glob_reason(glob)
        if reason is not None:
            _add(out, "components.non_component_globs", reason)


def _record_reason(name: str, entry: Any) -> str | None:
    """Return why one drill record is wrong, or ``None`` when it is sound."""
    if not isinstance(entry, dict) or set(entry) != DRILL_RECORD_FIELDS:
        return "record must hold exactly artifact, max_age_days and required_from"
    artifact, age = entry["artifact"], entry["max_age_days"]
    bare = isinstance(artifact, str) and bool(_ARTIFACT_NAME.fullmatch(artifact))
    checks = (
        (bare and ".." not in artifact, "artifact must be a bare name"),
        (_is_int(age) and age > 0, "max_age_days must be a positive integer"),
        (entry["required_from"] in PHASES, "required_from must be a phase P0 to P4"),
    )
    failed = next((reason for ok, reason in checks if not ok), None)
    if failed is None and _weekly_pitr_loosened(name, entry):
        floor = PITR_WEEKLY_MAX_AGE_DAYS
        failed = f"max_age_days is looser than the org plan floor ({floor})"
    return failed


def _weekly_pitr_loosened(name: str, entry: dict) -> bool:
    weekly = entry["required_from"] >= PITR_WEEKLY_PHASE
    return (
        name == "pitr-restore"
        and weekly
        and entry["max_age_days"] > PITR_WEEKLY_MAX_AGE_DAYS
    )


def _is_weekly_pitr(entry: dict) -> bool:
    """Whether a sound record is the weekly restore record the org plan requires."""
    return entry["max_age_days"] <= PITR_WEEKLY_MAX_AGE_DAYS


def _check_drill_components(node: dict, path: str, out: list[Finding]) -> None:
    components = node.get("components")
    if "components" in node and not (
        isinstance(components, list)
        and components
        and all(isinstance(c, str) and _CATALOG_ID.fullmatch(c) for c in components)
    ):
        _add(out, f"{path}.components", "must list catalog ids C-01 to C-37")


def _check_drill(name: str, node: Any, out: list[Finding]) -> None:
    path = f"drills.{name}"
    if not _check_mapping(node, path, {"components", "records"}, set(), out):
        return
    _check_drill_components(node, path, out)
    records = node.get("records")
    if "records" in node and not (isinstance(records, list) and records):
        _add(out, f"{path}.records", "must be a non-empty list of records")
        return
    _check_records(name, path, records or [], out)


def _check_records(name: str, path: str, records: list, out: list[Finding]) -> None:
    sound = True
    for index, entry in enumerate(records):
        reason = _record_reason(name, entry)
        if reason is not None:
            sound = False
            _add(out, f"{path}.records[{index}]", reason)
    weekly = any(_is_weekly_pitr(entry) for entry in records) if sound else True
    if name == "pitr-restore" and not weekly:
        _add(out, f"{path}.records", "needs a weekly record (7 days at most)")


def _check_drills(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, dict):
        _add(out, "drills", "must be a mapping")
        return
    if node and "pitr-restore" not in node:
        _add(out, "drills.pitr-restore", "the weekly pitr-restore drill is required")
    for name, entry in node.items():
        if name in DRILL_NAMES:
            _check_drill(name, entry, out)
        else:
            _add(out, f"drills.{name}", f"unknown drill, one of {list(DRILL_NAMES)}")


def _positive_number(value: Any) -> bool:
    return _is_number(value) and value > 0


def _price_ok(value: Any, *, zero_ok: bool = False) -> bool:
    """One positive number, or a non-empty list of them (the highest is priced)."""

    def one(item: Any) -> bool:
        return _is_number(item) and (item >= 0 if zero_ok else item > 0)

    if isinstance(value, list):
        return bool(value) and all(one(item) for item in value)
    return one(value)


def _check_price_table(node: Any, out: list[Finding]) -> None:
    path = "cost.price_table"
    if not _check_mapping(node, path, set(PRICE_FIELDS), set(), out):
        return
    for key in PRICE_FIELDS:
        zero_ok = key in ZERO_PRICE_FIELDS
        if key in node and not _price_ok(node[key], zero_ok=zero_ok):
            kind = "a number, not negative," if zero_ok else "a positive number"
            _add(out, f"{path}.{key}", f"must be {kind} or a non-empty list of them")


MIN_VAT_PERCENT = 20


def _check_cap(node: dict, out: list[Finding]) -> None:
    cap = node["cap_usd_incl_vat"]
    if not _positive_number(cap):
        _add(out, "cost.cap_usd_incl_vat", "must be a positive number")
    elif cap > COST_CAP_USD:
        _add(out, "cost.cap_usd_incl_vat", f"looser than the cap ({COST_CAP_USD})")


def _check_cost(node: Any, out: list[Finding]) -> None:
    required = {"cap_usd_incl_vat", "vat_percent", "scenario", "price_table"}
    if not _check_mapping(node, "cost", required, set(), out):
        return
    if "cap_usd_incl_vat" in node:
        _check_cap(node, out)
    vat = node.get("vat_percent", 0)
    if not (_is_number(vat) and MIN_VAT_PERCENT <= vat <= 100):
        _add(
            out,
            "cost.vat_percent",
            f"must be a number from {MIN_VAT_PERCENT} to 100, lower loosens the cap",
        )
    if node.get("scenario", "worst") != "worst":
        _add(out, "cost.scenario", "must be worst, a displayed price is refused")
    if "price_table" in node:
        _check_price_table(node["price_table"], out)


def _check_runner(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "runner", {"vcpu", "memory_gb"}, set(), out):
        return
    for key in ("vcpu", "memory_gb"):
        if key in node and not _positive_number(node[key]):
            _add(out, f"runner.{key}", "must be a positive number")


COMPANION_FIELDS = frozenset(
    {
        "name",
        "source",
        "commit",
        "tree_sha256",
        "licence",
        "skills_allow",
        "tier",
        "reviewed_on",
        "reviewed_by",
    }
)
COMPANION_FORBIDDEN = ("hooks", "mcp", "bin")
LICENCE_ALLOW = ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC")
LICENCE_CASE_BY_CASE = ("MPL-2.0", "CC-BY-4.0")
COMPANION_TIER = "T0"
BEST_PRACTICE_CATALOG = "contract/best-practices.yml"
SEVERITIES = ("blocking", "major", "advisory")
MCP_IDS = ("argocd", "kubernetes", "cloudflare")
MCP_CONTEXTS = ("local", "rehearsal", "main", "cloudflare-account")
# The instances that exist: argocd and kubernetes per cluster context, and the one
# cloudflare-account instance of the cloudflare server.
MCP_ID_CONTEXTS = {
    "argocd": ("local", "rehearsal", "main"),
    "kubernetes": ("local", "rehearsal", "main"),
    "cloudflare": ("cloudflare-account",),
}
MCP_SERVER_FIELDS = frozenset({"id", "context", "credential_env", "credential_path"})
MCP_SERVER_OPTIONAL = frozenset({"pin", "endpoint"})
# No `$`, `{` or `}` in the path: the host expands `${...}` in .mcp.json.
_MCP_ENDPOINT = re.compile(
    r"https?://(?P<host>[A-Za-z0-9.-]+)(?::(?P<port>[0-9]{1,5}))?(?:/[^\s@?#${}]*)?"
)
# A `local` host: localhost, a loopback address with octets of 0-255, a `.test` or
# `.localhost` name, or `host.docker.internal`, the name by which an instance that runs
# in a container reaches the host (the guard adds it to the `-local` launch).
_LOOPBACK_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
_LOCAL_ENDPOINT_HOST = re.compile(
    rf"localhost|127(?:\.{_LOOPBACK_OCTET}){{3}}|host\.docker\.internal"
    r"|[A-Za-z0-9.-]+\.(?:test|localhost)"
)
MCP_CREDENTIAL_PATH = "proxy"
MCP_CONTRACT = Path(__file__).resolve().parents[1] / "contract" / "mcp-servers.yml"


def _companion_label(index: int, entry: Any) -> str:
    name = entry.get("name") if isinstance(entry, dict) else None
    return f"companions[{name if _is_text(name) else index}]"


def _companion_pin_reasons(entry: dict) -> list[tuple[str, str]]:
    """Return the ``(key, reason)`` pairs of a companion's source, commit and hash."""
    rules = (
        (
            "source",
            _HTTPS_SOURCE,
            "must be an HTTPS repository URL without credentials",
        ),
        (
            "commit",
            _COMMIT,
            "must be a full 40-hex commit, not a tag, branch or short hash",
        ),
        ("tree_sha256", _TREE_HASH, "must be a 64-hex tree hash"),
    )
    found = []
    for key, pattern, reason in rules:
        value = entry.get(key)
        if key in entry and not (isinstance(value, str) and pattern.fullmatch(value)):
            found.append((key, reason))
    return found


def _companion_licence_reason(entry: dict) -> str | None:
    licence = entry.get("licence")
    if licence in LICENCE_ALLOW:
        return None
    if licence in LICENCE_CASE_BY_CASE:
        if _is_text(entry.get("licence_reason")):
            return None
        return "a case-by-case licence needs a written licence_reason"
    return "must be on the licence allow-list"


_SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def _skill_names_ok(value: Any) -> bool:
    return (
        _text_list_ok(value)
        and bool(value)
        and len(set(value)) == len(value)
        and all(_SKILL_NAME.fullmatch(name) for name in value)
    )


def _companion_values(entry: dict) -> list[tuple[str, str]]:
    skills = entry.get("skills_allow")
    rules = (
        ("tier", entry.get("tier") == COMPANION_TIER, "must be T0 (Markdown only)"),
        (
            "skills_allow",
            _skill_names_ok(skills),
            "must be a non-empty list of distinct skill names (a-z, 0-9, -)",
        ),
        ("reviewed_on", _valid_date(entry.get("reviewed_on")), "must be a date"),
        ("name", _is_text(entry.get("name")), "must be a non-empty string"),
        (
            "reviewed_by",
            _is_text(entry.get("reviewed_by")),
            "must be a non-empty string",
        ),
    )
    return [(key, reason) for key, ok, reason in rules if key in entry and not ok]


def _companion_fields(entry: dict) -> list[tuple[str, str]]:
    found = _companion_pin_reasons(entry)
    if "licence" in entry:
        reason = _companion_licence_reason(entry)
        if reason is not None:
            found.append(("licence", reason))
    return found + _companion_values(entry)


def _check_companion(index: int, entry: Any, out: list[Finding]) -> None:
    label = _companion_label(index, entry)
    if not isinstance(entry, dict):
        _add(out, f"companions[{index}]", "must be a mapping")
        return
    for key in entry:
        if key in COMPANION_FORBIDDEN:
            _add(out, f"{label}.{key}", "forbidden key: a companion is Markdown only")
        elif key not in COMPANION_FIELDS and key != "licence_reason":
            _add(out, f"{label}.{key}", "unknown key")
    for key in sorted(COMPANION_FIELDS - entry.keys()):
        _add(out, f"{label}.{key}", "missing required key")
    for key, reason in _companion_fields(entry):
        _add(out, f"{label}.{key}", reason)


def _check_companions(node: Any, out: list[Finding]) -> None:
    if not isinstance(node, list):
        _add(out, "companions", "must be a list of pinned companions")
        return
    for index, entry in enumerate(node):
        _check_companion(index, entry, out)
    names = [e["name"] for e in node if isinstance(e, dict) and _is_text(e.get("name"))]
    if len(set(names)) != len(names):
        _add(out, "companions", "must not repeat a companion name")


def _check_best_practices(node: Any, out: list[Finding]) -> None:
    keys = {"catalog", "min_blocking_severity", "waivers"}
    if not _check_mapping(node, "best_practices", set(), keys, out):
        return
    if "catalog" in node and node["catalog"] != BEST_PRACTICE_CATALOG:
        _add(out, "best_practices.catalog", f"must be {BEST_PRACTICE_CATALOG}")
    severity = node.get("min_blocking_severity")
    if "min_blocking_severity" in node and severity not in SEVERITIES:
        _add(
            out,
            "best_practices.min_blocking_severity",
            f"must be one of {', '.join(SEVERITIES)}",
        )
    if "waivers" in node and node["waivers"] != []:
        _add(out, "best_practices.waivers", "must be an empty list: no waiver exists")


def _literal_secret(value: str) -> bool:
    return secret_shapes.mask(value) != value or _TOKEN_PREFIX.search(value) is not None


def _scan_literals(node: Any, path: str, out: list[Finding]) -> None:
    """Report each string below ``path`` that looks like a token; never echo it."""
    if isinstance(node, dict):
        children = [(_join(path, str(key)), value) for key, value in node.items()]
    elif isinstance(node, list):
        children = [(f"{path}[{i}]", value) for i, value in enumerate(node)]
    else:
        if isinstance(node, str) and _literal_secret(node):
            _add(out, path, "holds a literal credential; give a variable name instead")
        return
    for child_path, child in children:
        _scan_literals(child, child_path, out)


def _credential_path_reason(value: Any) -> str | None:
    if value == MCP_CREDENTIAL_PATH:
        return None
    if value == "launcher":
        return "launcher is deferred; the only value is proxy"
    if isinstance(value, str) and _CREDENTIAL_FILE.search(value):
        return "must not be a path to a credential file; the only value is proxy"
    return "must be proxy"


def _env_names_ok(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(name, str) and _ENV_NAME.fullmatch(name) for name in value)
    )


def _allowed_contexts(server_id: Any) -> tuple[str, ...]:
    if isinstance(server_id, str):
        return MCP_ID_CONTEXTS.get(server_id, MCP_CONTEXTS)
    return MCP_CONTEXTS


def _contexts_ok(value: Any, server_id: Any = None) -> bool:
    allowed = _allowed_contexts(server_id)
    return (
        _text_list_ok(value)
        and bool(value)
        and len(set(value)) == len(value)
        and all(name in allowed for name in value)
    )


def _context_hint(server_id: Any) -> str:
    allowed = ", ".join(_allowed_contexts(server_id))
    return f"must be a non-empty subset of {allowed} without repeats"


def endpoint_url_ok(target: Any, url: Any) -> bool:
    """A base URL with a port of 1-65535; `https` unless the target is `local`.

    The `local` target names a local host only and may use plain `http`; every shared
    target needs `https`, so the read-only token never travels in cleartext.
    """
    found = _MCP_ENDPOINT.fullmatch(url) if isinstance(url, str) else None
    if found is None:
        return False
    port = found.group("port")
    if port is not None and not 1 <= int(port) <= 65535:
        return False
    if target != "local":
        return url.startswith("https://")
    return _LOCAL_ENDPOINT_HOST.fullmatch(found.group("host")) is not None


def _endpoint_ok(value: Any, context: Any) -> bool:
    """A map of declared target to a base URL without credentials, query or fragment."""
    names = context if isinstance(context, list) else []
    return (
        isinstance(value, dict)
        and bool(value)
        and all(
            key in names and endpoint_url_ok(key, url) for key, url in value.items()
        )
    )


def _mcp_server_reasons(entry: dict) -> list[tuple[str, str]]:
    rules = (
        (
            "endpoint",
            _endpoint_ok(entry.get("endpoint"), entry.get("context")),
            "must map declared contexts to base URLs without credentials, `${` or a "
            "port outside 1-65535; https for a shared target; local names a local host",
        ),
        ("id", entry.get("id") in MCP_IDS, f"must be one of {', '.join(MCP_IDS)}"),
        (
            "context",
            _contexts_ok(entry.get("context"), entry.get("id")),
            _context_hint(entry.get("id")),
        ),
        (
            "credential_env",
            _env_names_ok(entry.get("credential_env")),
            "must be a non-empty list of variable names",
        ),
        ("pin", _is_text(entry.get("pin")), "must be a non-empty pin reference"),
    )
    return [(key, reason) for key, ok, reason in rules if key in entry and not ok]


def _check_mcp_server(index: int, entry: Any, out: list[Finding]) -> None:
    path = f"mcp.servers[{index}]"
    if not _check_mapping(entry, path, MCP_SERVER_FIELDS, MCP_SERVER_OPTIONAL, out):
        return
    reasons = _mcp_server_reasons(entry)
    if "credential_path" in entry:
        reason = _credential_path_reason(entry["credential_path"])
        if reason is not None:
            reasons.append(("credential_path", reason))
    for key, reason in reasons:
        _add(out, f"{path}.{key}", reason)


def _check_mcp(node: Any, out: list[Finding]) -> None:
    if not _check_mapping(node, "mcp", set(), {"servers"}, out):
        return
    _scan_literals(node, "mcp", out)
    servers = node.get("servers", [])
    if not isinstance(servers, list):
        _add(out, "mcp.servers", "must be a list of server declarations")
        return
    seen: set[str] = set()
    for index, entry in enumerate(servers):
        _check_mcp_server(index, entry, out)
        server_id = entry.get("id") if isinstance(entry, dict) else None
        if isinstance(server_id, str) and server_id in seen:
            _add(out, f"mcp.servers[{index}].id", "must not repeat a server id")
        if isinstance(server_id, str):
            seen.add(server_id)


def _contract_states(path: Path) -> dict[str, dict] | None:
    """Entries of the MCP contract by id; None when the contract is unusable."""
    try:
        doc = miniyaml.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entries = doc.get("servers") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return None
    return {
        entry["id"]: entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }


def loopback_host(url: str) -> bool:
    """True for a loopback host: inside a container it is the container itself."""
    host = (urlsplit(url).hostname or "").casefold()
    return host == "localhost" or host.endswith(".localhost") or host.startswith("127.")


def _check_mcp_url(path: str, context: str, url: Any, out: list[Finding]) -> None:
    if not isinstance(url, str) or not url.strip():
        _add(out, path, f"needs a base URL for the context {context}")
    elif context == "local" and loopback_host(url):
        reason = "the local URL must not be a loopback host: use host.docker.internal"
        _add(out, path, reason)


def _check_mcp_endpoints(
    index: int, server: dict, entry: dict, out: list[Finding]
) -> None:
    """`endpoint_env` needs a URL per context; `kubeconfig_file`, per shared one."""
    prefix = f"mcp.servers[{index}]."
    if any(p.startswith(prefix) for p, _ in out):
        return
    every = bool(entry.get("endpoint_env"))
    if not (every or entry.get("kubeconfig_file")):
        return
    endpoint = server.get("endpoint")
    urls = endpoint if isinstance(endpoint, dict) else {}
    for context in server.get("context") or []:
        if not every and context == "local":
            continue
        _check_mcp_url(f"{prefix}endpoint", context, urls.get(context), out)


def _check_mcp_deferred(
    node: Any, contract: str | Path | None, out: list[Finding]
) -> None:
    """Refuse a deferred server and a server without the endpoints its entry needs."""
    servers = node.get("servers") if isinstance(node, dict) else None
    path = Path(contract) if contract else MCP_CONTRACT
    if not isinstance(servers, list) or not path.is_file():
        return
    states = _contract_states(path)
    if states is None:
        _add(out, "mcp", "the MCP contract cannot be read")
        return
    for index, server in enumerate(servers):
        _check_mcp_entry(index, server, states, out)


def _check_mcp_entry(
    index: int, server: Any, states: dict[str, dict], out: list[Finding]
) -> None:
    server_id = server.get("id") if isinstance(server, dict) else None
    entry = states.get(server_id) if isinstance(server_id, str) else None
    if entry is None:
        return
    if entry.get("state") == "deferred":
        _add(out, f"mcp.servers[{index}].id", "the contract entry is deferred")
    else:
        _check_mcp_endpoints(index, server, entry, out)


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


def local_registry_reason(value: Any) -> str | None:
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
        reason = local_registry_reason(node["local_registry_pattern"])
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
        node.get("contract_version_ceiling", 1),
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
    profile: dict,
    repo: str | Path,
    today: date,
    out: list[Finding],
    mcp_contract: str | Path | None = None,
) -> None:
    simple = {
        "rollout": _check_rollout,
        "wait": _check_wait,
        "images": _check_images,
        "flags": _check_flags,
        "components": _check_components,
        "drills": _check_drills,
        "cost": _check_cost,
        "runner": _check_runner,
        "companions": _check_companions,
        "best_practices": _check_best_practices,
        "mcp": _check_mcp,
    }
    for key, check in simple.items():
        if key in profile:
            check(profile[key], out)
    if "mcp" in profile:
        _check_mcp_deferred(profile["mcp"], mcp_contract, out)
    if "hosting_scope" in profile:
        _check_hosting_scope(profile["hosting_scope"], profile, out)
    if "capabilities" in profile:
        _check_capabilities(profile["capabilities"], profile, out)
    _check_platform_repo(profile, out)
    if "bootstrap" in profile:
        _check_bootstrap(profile["bootstrap"], profile, repo, today, out)


def validate(
    profile: Any,
    repo: str | Path = ".",
    today: date | None = None,
    mcp_contract: str | Path | None = None,
) -> list[Finding]:
    """Return every finding of a parsed profile, in a fixed order.

    ``repo`` locates the platform contract that a ``bootstrap`` entry is checked
    against and ``today`` (default: the current date) dates its expiry.
    ``mcp_contract`` (default: the plugin contract, when it exists) lists the deferred
    MCP servers that a profile must not enable.
    """
    out: list[Finding] = []
    if not _check_mapping(profile, "", REQUIRED_KEYS, OPTIONAL_KEYS, out):
        return out
    for key, check in _SECTION_CHECKS.items():
        if key in profile:
            check(profile[key], out)
    _check_rules_of_story_1_16(profile, repo, today or date.today(), out, mcp_contract)
    return out


def load_profile(
    path: str | Path | None = None,
    repo: str | Path = ".",
    today: date | None = None,
    mcp_contract: str | Path | None = None,
) -> dict:
    """Read, parse and validate a profile; raise ``ProfileError`` on any finding.

    ``today`` dates the expiry of a ``bootstrap`` entry (default: the clock);
    ``mcp_contract`` is passed to ``validate``.
    """
    target = Path(path) if path else Path(repo) / PROFILE_PATH
    try:
        profile = miniyaml.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise ProfileError([("profile", f"cannot read: {reason}")]) from exc
    findings = validate(profile, repo, today, mcp_contract)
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
