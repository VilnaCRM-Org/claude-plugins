"""Check the platform contract ``contract/platform-contract.yml`` (Story 2.1).

``validate <file>`` reads the contract, checks its shape (unknown keys, missing
keys, wrong types) and then its values against the closed vocabularies of this
module: the four stack commands with the exit codes 0 to 3 and the last-line
JSON keys, the environments, the standard metric set, the three recording
rules, the three AnalysisTemplates with the rule each one reads, the Rollout
rules, the flag-key rule with its examples, the exposure ladder and the health
paths.

Exit 0 prints ``VALID``. Exit 1 prints one ``VIOLATION: <rule>: <detail>`` line
for each finding. Exit 2 means the file cannot be read. The manifest, Makefile
and deploy-diff commands follow in later stories of the plan.

``lint-manifests <dir>`` (Story 2.2) reads the rendered
manifests of a directory (YAML, multi-document, searched recursively) and checks
the zero-downtime baseline of every Argo ``Rollout``: the four workload labels,
the Rollout name equal to its service, the canary strategy with
``maxUnavailable: 0``, two replicas, a PodDisruptionBudget, a readiness and a
startup probe, a ``preStop`` sleep with a ``terminationGracePeriodSeconds``
longer than the drain, a hostname topology spread, an HPA, a ServiceMonitor, a
NetworkPolicy, the three AnalysisTemplates (referenced by the Rollout, each with
a ``<template>-min-traffic`` metric that sets both a ``successCondition`` and a
``failureCondition`` (Argo Rollouts calls a measurement Inconclusive when neither
matches), a metric that reads its recording rule, and metric names that are unique
across the three templates because Argo Rollouts merges them). Exit 0 prints
``OK``; exit 1 prints one ``VIOLATION: <rule>: <detail>`` line per finding. A
document the reader cannot parse (an anchor, a tag, an alias) prints
``not run (unsupported input)`` and exits 1, never a pass. Exit 2 means the
directory cannot be read. A Deployment, StatefulSet or DaemonSet is a finding,
because only a Rollout carries the baseline.

Story 2.3 adds the per-environment rules. ``lint-manifests <dir> --env
local|test|prod`` (``--env`` is required with a directory, a call without it exits
2) also checks that an image is a digest-pinned ``ghcr.io`` image (``local`` also
accepts an image of the local registry pattern, tags allowed), that a ``Secret``
carries no data (``local`` accepts one labelled ``vilna.io/dev-secret: "true"``),
that no resource has a Kyverno kind and that no ``release.yaml`` sits in the render
set. ``--compare LOCAL TEST PROD`` compares the chart reference and chart digest
(the annotations ``vilna.io/chart-ref`` and ``vilna.io/chart-digest``) of three
render sets; image digests are not compared. ``lint-deploy-diff <diff> --opener
agent|app --body FILE`` checks a pull request diff against the ownership rule of the
release path: the release file is App-owned, an App diff stays inside the release,
ref and flag-file shapes, and an agent diff changes one add-on pin. The body file is
reserved for a later check; it is only read to prove that it exists.

Story 8.21 extends ``lint-deploy-diff`` for the platform kinds. ``--catalog [FILE]``
(the shipped catalog when no file is given) prints one ``COMPONENT: <id> kinds=...
files=...`` line for each catalog component that owns a changed file and reports each
file that no component owns and no non-component glob allows as an ``unowned``
violation, so a docs-only diff prints no component and exits 0. An agent diff that
changes a system-upgrade-controller ``Plan`` (a YAML file with ``kind: Plan``) is also
checked: a ``version`` that moves more than one minor from the previous pin and a
``concurrency`` above 1 are ``upgrade plan`` violations that name the field and both
values.

Story 2.4 adds ``lint-makefile <Makefile>``: the four stack targets
(``stack-up``, ``stack-test``, ``stack-logs``, ``stack-down``) must exist, each with a
``## help`` comment on its target line, in the Makefile or an ``include`` file. With
``--credentials`` the Makefile, its ``include`` files and the scripts its recipes name
are also scanned line by line; a ``KUBECONFIG=`` or ``--kubeconfig`` other than the
isolated file, a ``--context`` or ``--kube-context`` that is not ``k3d-*``, a path under
``.kube``, ``.pulumi`` or ``.aws``, a ``credentials`` file and ``pulumi
up|destroy|login`` are findings that name file and line. Names resolve against the
directory of the Makefile, as make does. An include or recipe file that cannot be
scanned (outside that directory, a variable, unreadable or over 1 MB) is a
``not scanned`` finding, so the lint fails closed.
It is a guard for honest mistakes, not a sandbox.
``check-last-line <file>`` checks the last non-empty line of a captured stack command
output: a JSON object with exactly the keys ``command``, ``status`` and ``services``.
Both print ``VIOLATION: <rule>: <detail>`` per finding and exit 1; exit 2 means an
unreadable file.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_catalog  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = [
    "ANALYSIS_TEMPLATES",
    "classify_diff",
    "compare_charts",
    "lint_deploy_diff",
    "ENVIRONMENTS",
    "FLAG_PATTERN",
    "LADDER",
    "RECORDING_RULES",
    "flag_key_valid",
    "check_last_line",
    "lint_makefile",
    "lint_manifests",
    "main",
    "validate",
    "validate_file",
]

Finding = tuple[str, str]

CONTRACT_VERSION = 1
ENVIRONMENTS = ("local", "test", "prod")
STACK_COMMANDS = ("stack-up", "stack-test", "stack-logs", "stack-down")
EXTRA_COMMANDS = ("k3d-up", "deploy-local", "rollout-dryrun", "k3d-down")
STACK_STATUSES = ("planned", "available")
EXIT_CODES = (0, 1, 2, 3)
LAST_LINE_KEYS = ("command", "status", "services")
STANDARD_METRICS = (
    "http_server_requests_total",
    "http_server_request_duration_seconds",
    "kube_pod_container_status_restarts_total",
)
FORBIDDEN_METRIC_LABELS = frozenset(
    {"user", "user_id", "request_id", "trace_id", "session_id", "email"}
)
RECORDING_RULES = (
    "service:http_error_ratio:rate5m",
    "service:http_server_request_duration_seconds:p95_5m",
    "service:container_restarts:increase15m",
)
RULE_SOURCES = dict(zip(RECORDING_RULES, STANDARD_METRICS, strict=True))
ANALYSIS_TEMPLATES = {
    "error-rate": RECORDING_RULES[0],
    "latency-p95": RECORDING_RULES[1],
    "restarts": RECORDING_RULES[2],
}
LABELS = (
    "app.kubernetes.io/name",
    "vilna.io/env",
    "vilna.io/team",
    "vilna.io/flag-set",
)
LOG_FIELDS = ("service", "env", "trace_id", "request_id", "level", "message")
FLAG_PATTERN = r"^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$"
LADDER = ("qa-cohort", "1", "5", "25", "50-ab", "100")
HEALTH = {"liveness": "/ping", "readiness": "/api/health", "startup": "/ping"}
_FLAG_RE = re.compile(FLAG_PATTERN)

_NAMED = {"name": str, "command": str}
SCHEMA: dict[str, Any] = {
    "contract_version": int,
    "stack": {
        "status": str,
        "commands": [_NAMED],
        "extra_commands": [_NAMED],
        "exit_codes": [{"code": int, "meaning": str}],
        "last_line_keys": [str],
        "statuses": [str],
    },
    "environments": [str],
    "urls": {"local": str, "remote_hosts": [str], "domain_source": str},
    "namespaces": {
        "prod": str,
        "test": str,
        "qa": str,
        "platform": [str],
        "test_suffixed": [str],
    },
    "labels": {
        "workload": [str],
        "env_values": [str],
        "flag_set_without_flags": str,
        "namespace_tier": str,
    },
    "metrics": [{"name": str, "type": str, "labels": [str]}],
    "recording_rules": [{"name": str, "source": str}],
    "logs": {"format": str, "fields": [str], "levels": [str]},
    "rollout": {
        "name_rule": str,
        "strategy": str,
        "max_unavailable": int,
        "application_name": str,
    },
    "analysis_templates": [
        {
            "name": str,
            "kind": str,
            "reads": str,
            "min_traffic": bool,
            "no_data": str,
        }
    ],
    "workload_names": {
        "hpa": str,
        "pdb": str,
        "servicemonitor": str,
        "networkpolicy": str,
    },
    "images": {
        "registry": str,
        "image_form": str,
        "local_registry_pattern": str,
        "chart_form": str,
        "library_chart": str,
        "identical_across_environments": [str],
        "image_digest_compared": bool,
    },
    "release": {
        "path": str,
        "writer": str,
        "test_follows": str,
        "prod_follows": str,
        "annotations": [str],
    },
    "secrets": {"test": str, "prod": str, "local": str, "dev_secret_label": str},
    "flags": {
        "key_pattern": str,
        "valid_examples": [str],
        "invalid_examples": [str],
        "definitions": [str],
        "default": str,
        "change_via": str,
        "evaluation": str,
    },
    "ladder": [str],
    "health": {"liveness": str, "readiness": str, "startup": str},
}


def flag_key_valid(key: str) -> bool:
    """Return whether ``key`` is a flag key ``<service>.<feature>`` in kebab-case."""
    return _FLAG_RE.fullmatch(key) is not None


def _type_ok(value: Any, kind: type) -> bool:
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, kind)


def _shape(path: str, value: Any, schema: Any, out: list[Finding]) -> None:
    """Append the shape findings of ``value`` against ``schema`` to ``out``."""
    if isinstance(schema, dict):
        _shape_mapping(path, value, schema, out)
    elif isinstance(schema, list):
        _shape_list(path, value, schema[0], out)
    elif not _type_ok(value, schema):
        out.append(("type", f"{path}: must be {schema.__name__}"))


def _shape_mapping(path: str, value: Any, schema: dict, out: list[Finding]) -> None:
    if not isinstance(value, dict):
        out.append(("type", f"{path or 'contract'}: must be a mapping"))
        return
    prefix = f"{path}." if path else ""
    for key in value:
        if key not in schema:
            out.append(("unknown key", f"{prefix}{key}"))
    for key, sub in schema.items():
        if key not in value:
            out.append(("missing key", f"{prefix}{key}"))
        else:
            _shape(f"{prefix}{key}", value[key], sub, out)


def _shape_list(path: str, value: Any, item: Any, out: list[Finding]) -> None:
    if not isinstance(value, list):
        out.append(("type", f"{path}: must be a list"))
        return
    for index, element in enumerate(value):
        _shape(f"{path}[{index}]", element, item, out)


def _expect(
    out: list[Finding], rule: str, where: str, actual: Any, expected: Any
) -> None:
    if actual != expected:
        out.append((rule, f"{where}: expected {expected!r}, found {actual!r}"))


def _expect_names(
    out: list[Finding], rule: str, where: str, actual: list, expected: tuple
) -> None:
    missing = [name for name in expected if name not in actual]
    extra = [name for name in actual if name not in expected]
    if missing or extra:
        out.append((rule, f"{where}: missing {missing}, outside the set {extra}"))
    elif list(actual) != list(expected):
        out.append((rule, f"{where}: out of order, expected {list(expected)}"))


def _check_stack(doc: dict, out: list[Finding]) -> None:
    stack = doc["stack"]
    names = [entry["name"] for entry in stack["commands"]]
    _expect_names(out, "stack command", "stack.commands", names, STACK_COMMANDS)
    extra = [entry["name"] for entry in stack["extra_commands"]]
    _expect_names(out, "stack command", "stack.extra_commands", extra, EXTRA_COMMANDS)
    codes = [entry["code"] for entry in stack["exit_codes"]]
    _expect_names(out, "exit code", "stack.exit_codes", codes, EXIT_CODES)
    _expect_names(
        out,
        "last line",
        "stack.last_line_keys",
        stack["last_line_keys"],
        LAST_LINE_KEYS,
    )
    if stack["status"] not in STACK_STATUSES:
        out.append(
            (
                "stack status",
                f"stack.status: {stack['status']!r} is not in {list(STACK_STATUSES)}",
            )
        )


def _check_basics(doc: dict, out: list[Finding]) -> None:
    _expect(
        out,
        "contract version",
        "contract_version",
        doc["contract_version"],
        CONTRACT_VERSION,
    )
    _expect_names(out, "environment", "environments", doc["environments"], ENVIRONMENTS)
    _expect_names(out, "label", "labels.workload", doc["labels"]["workload"], LABELS)
    _expect_names(
        out, "label", "labels.env_values", doc["labels"]["env_values"], ENVIRONMENTS
    )
    _expect_names(out, "log field", "logs.fields", doc["logs"]["fields"], LOG_FIELDS)
    _expect(out, "health", "health", doc["health"], HEALTH)


def _check_metrics(doc: dict, out: list[Finding]) -> None:
    names = [entry["name"] for entry in doc["metrics"]]
    _expect_names(out, "metric", "metrics", names, STANDARD_METRICS)
    for entry in doc["metrics"]:
        bad = sorted(FORBIDDEN_METRIC_LABELS.intersection(entry["labels"]))
        if bad:
            out.append(
                ("metric label", f"metrics.{entry['name']}: identifier labels {bad}")
            )
    rules = [entry["name"] for entry in doc["recording_rules"]]
    _expect_names(out, "recording rule", "recording_rules", rules, RECORDING_RULES)
    for entry in doc["recording_rules"]:
        if entry["source"] not in STANDARD_METRICS:
            out.append(
                (
                    "recording rule",
                    f"{entry['name']}: source {entry['source']!r} is not standard",
                )
            )
        elif entry["name"] in RULE_SOURCES:
            _expect(
                out,
                "recording rule",
                f"recording_rules.{entry['name']}.source",
                entry["source"],
                RULE_SOURCES[entry["name"]],
            )


def _check_templates(doc: dict, out: list[Finding]) -> None:
    names = [entry["name"] for entry in doc["analysis_templates"]]
    _expect_names(
        out, "analysis template", "analysis_templates", names, tuple(ANALYSIS_TEMPLATES)
    )
    for entry in doc["analysis_templates"]:
        where = f"analysis_templates.{entry['name']}"
        pinned = ANALYSIS_TEMPLATES.get(entry["name"])
        if pinned is not None:
            _expect(out, "analysis template", f"{where}.reads", entry["reads"], pinned)
        _expect(
            out, "analysis template", f"{where}.kind", entry["kind"], "AnalysisTemplate"
        )
        _expect(
            out, "analysis template", f"{where}.min_traffic", entry["min_traffic"], True
        )
        _expect(
            out,
            "analysis template",
            f"{where}.no_data",
            entry["no_data"],
            "inconclusive",
        )


def _check_rollout(doc: dict, out: list[Finding]) -> None:
    rollout = doc["rollout"]
    _expect(
        out, "rollout name", "rollout.name_rule", rollout["name_rule"], "equals-service"
    )
    _expect(out, "rollout strategy", "rollout.strategy", rollout["strategy"], "canary")
    _expect(
        out, "rollout surge", "rollout.max_unavailable", rollout["max_unavailable"], 0
    )
    for key, value in doc["workload_names"].items():
        _expect(out, "workload name", f"workload_names.{key}", value, "equals-service")


def _check_flags(doc: dict, out: list[Finding]) -> None:
    flags = doc["flags"]
    _expect(out, "flag key", "flags.key_pattern", flags["key_pattern"], FLAG_PATTERN)
    for key in flags["valid_examples"]:
        if not flag_key_valid(key):
            out.append(
                ("flag key", f"flags.valid_examples: {key!r} violates the key rule")
            )
    for key in flags["invalid_examples"]:
        if flag_key_valid(key):
            out.append(
                ("flag key", f"flags.invalid_examples: {key!r} satisfies the key rule")
            )
    _expect(out, "flag default", "flags.default", flags["default"], "off")
    _expect(out, "flag change", "flags.change_via", flags["change_via"], "pull-request")
    _expect(
        out, "flag evaluation", "flags.evaluation", flags["evaluation"], "fail-closed"
    )
    _expect(out, "ladder", "ladder", doc["ladder"], list(LADDER))


def _check_release(doc: dict, out: list[Finding]) -> None:
    _expect(
        out, "release", "release.writer", doc["release"]["writer"], "org-github-app"
    )
    _expect(out, "images", "images.registry", doc["images"]["registry"], "ghcr.io")
    _expect(
        out,
        "images",
        "images.image_digest_compared",
        doc["images"]["image_digest_compared"],
        False,
    )
    for env in ("test", "prod"):
        _expect(
            out, "secrets", f"secrets.{env}", doc["secrets"][env], "sealed-secret-only"
        )


_CHECKS = (
    _check_basics,
    _check_stack,
    _check_metrics,
    _check_templates,
    _check_rollout,
    _check_flags,
    _check_release,
)


def validate(doc: Any) -> list[Finding]:
    """Return every finding of a parsed contract, in a fixed order."""
    out: list[Finding] = []
    _shape("", doc, SCHEMA, out)
    if out:
        return out
    for check in _CHECKS:
        check(doc, out)
    return out


def validate_file(path: str | Path) -> list[Finding]:
    """Read ``path`` and return its findings; raise ``OSError`` if it is unreadable."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        doc = miniyaml.loads(text)
    except miniyaml.YamlError as error:
        return [("unreadable", str(error))]
    return validate(doc)


# --- lint-manifests (Story 2.2) -------------------------------------------------

NOT_RUN = "not run (unsupported input)"
SERVICE_LABEL = LABELS[0]
MIN_TRAFFIC_SUFFIX = "-min-traffic"
SPREAD_KEY = "kubernetes.io/hostname"
SPREAD_POLICY = "ScheduleAnyway"
MIN_REPLICAS = 2
MANIFEST_SUFFIXES = (".yaml", ".yml")
COMPANIONS = (
    ("pdb", "PodDisruptionBudget"),
    ("hpa", "HorizontalPodAutoscaler"),
    ("servicemonitor", "ServiceMonitor"),
    ("networkpolicy", "NetworkPolicy"),
)
PROBES = (("readiness probe", "readinessProbe"), ("startup probe", "startupProbe"))
_SLEEP_RE = re.compile(r"(?:^|[\s;&|/])sleep\s+(\d+)\b")

Index = dict[tuple[str, str], dict]


class UnsupportedInput(Exception):
    """A manifest document that the reader cannot turn into a resource."""


def _dig(node: Any, *path: str) -> Any:
    """Return the value at ``path`` of nested mappings, or ``None``."""
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _is_int(value: Any) -> bool:
    return _type_ok(value, int)


def _at_least(value: Any, floor: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= floor


def _text(value: Any) -> bool:
    return isinstance(value, str) and value != ""


def _documents_of(path: Path, name: str) -> list[dict]:
    try:
        documents = miniyaml.loads_all(path.read_text(encoding="utf-8"))
    except (miniyaml.YamlError, UnicodeDecodeError) as error:
        raise UnsupportedInput(
            f"file {name!r} cannot be read as resources ({error})"
        ) from error
    for document in documents:
        if not isinstance(document, dict) or not _text(document.get("kind")):
            raise UnsupportedInput(
                f"file {name!r} holds a document that is not a resource with a kind"
            )
    return documents


def load_manifests(directory: str | Path) -> list[dict]:
    """Return every resource of the YAML files under ``directory``, sorted by path.

    Raise ``OSError`` if the directory is unreadable and ``UnsupportedInput`` if a
    file cannot be read as a stream of resources.
    """
    root = Path(directory)
    if not root.is_dir():
        raise NotADirectoryError(f"{directory} is not a directory")
    resources: list[dict] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in MANIFEST_SUFFIXES:
            resources.extend(_documents_of(path, str(path.relative_to(root))))
    return resources


def _index(resources: list[dict]) -> Index:
    found: Index = {}
    for resource in resources:
        name = _dig(resource, "metadata", "name")
        if _text(name):
            found[(resource["kind"], name)] = resource
    return found


def _check_labels(resource: dict, where: str, out: list[Finding]) -> None:
    labels = _dig(resource, "metadata", "labels")
    labels = labels if isinstance(labels, dict) else {}
    for label in LABELS:
        if not _text(labels.get(label)):
            out.append(("label", f"{where} is missing label {label}"))


def _service_of(rollout: dict) -> str:
    """Return the service name: the name label, else the Rollout name."""
    label = _dig(rollout, "metadata", "labels", SERVICE_LABEL)
    return label if _text(label) else str(_dig(rollout, "metadata", "name"))


def _check_identity(rollout: dict, where: str, out: list[Finding]) -> None:
    _check_labels(rollout, where, out)
    service = _dig(rollout, "metadata", "labels", SERVICE_LABEL)
    if _text(service) and service != _dig(rollout, "metadata", "name"):
        out.append(
            (
                "rollout name",
                f"{where} has a name that differs from service {service!r}",
            )
        )


def _check_strategy(rollout: dict, where: str, out: list[Finding]) -> dict:
    """Check the canary strategy and return the canary mapping (empty if absent)."""
    canary = _dig(rollout, "spec", "strategy", "canary")
    if not isinstance(canary, dict):
        out.append(("rollout strategy", f"{where} has a strategy that is not canary"))
        canary = {}
    else:
        surge = canary.get("maxUnavailable")
        if not (_is_int(surge) and surge == 0):
            out.append(
                ("max unavailable", f"{where} has maxUnavailable {surge!r}, not 0")
            )
    replicas = _dig(rollout, "spec", "replicas")
    if not _at_least(replicas, MIN_REPLICAS):
        out.append(
            ("replicas", f"{where} has replicas {replicas!r}, need {MIN_REPLICAS}")
        )
    return canary


def _sleep_seconds(hook: Any) -> int | None:
    """Return the seconds a ``preStop`` hook sleeps, or ``None`` if it does not."""
    seconds = _dig(hook, "sleep", "seconds")
    if _is_int(seconds):
        return seconds
    command = _dig(hook, "exec", "command")
    if isinstance(command, list):
        match = _SLEEP_RE.search(" ".join(str(part) for part in command))
        if match:
            return int(match.group(1))
    return None


def _check_container(container: Any, where: str, out: list[Finding]) -> int:
    """Check probes and ``preStop`` of one container; return its drain seconds."""
    container = container if isinstance(container, dict) else {}
    name = container.get("name", "?")
    for rule, key in PROBES:
        if not isinstance(container.get(key), dict):
            out.append((rule, f"{where} has container {name} with no {key}"))
    hook = _dig(container, "lifecycle", "preStop")
    drain = _sleep_seconds(hook)
    if drain is None:
        out.append(("prestop", f"{where} has container {name} with no preStop sleep"))
        return 0
    return drain


def _spread_ok(constraints: Any) -> bool:
    return isinstance(constraints, list) and any(
        isinstance(item, dict)
        and item.get("topologyKey") == SPREAD_KEY
        and item.get("whenUnsatisfiable") == SPREAD_POLICY
        for item in constraints
    )


def _check_pod(rollout: dict, where: str, out: list[Finding]) -> None:
    pod = _dig(rollout, "spec", "template", "spec")
    pod = pod if isinstance(pod, dict) else {}
    containers = pod.get("containers")
    if not isinstance(containers, list) or not containers:
        out.append(("containers", f"{where} has a pod template with no container"))
        drains = [0]
    else:
        drains = [_check_container(item, where, out) for item in containers]
    drain = max(drains)
    grace = pod.get("terminationGracePeriodSeconds")
    if not _at_least(grace, drain + 1):
        out.append(
            (
                "grace period",
                f"{where} has terminationGracePeriodSeconds {grace!r}, not longer"
                f" than the drain of {drain}s",
            )
        )
    if not _spread_ok(pod.get("topologySpreadConstraints")):
        out.append(
            (
                "topology spread",
                f"{where} has no {SPREAD_POLICY} spread over {SPREAD_KEY}",
            )
        )


def _check_companions(service: str, index: Index, out: list[Finding]) -> None:
    for rule, kind in COMPANIONS:
        if (kind, service) not in index:
            out.append((rule, f"no {kind} named {service!r} for that service"))


def _metrics_of(template: dict) -> list[dict]:
    metrics = _dig(template, "spec", "metrics")
    if not isinstance(metrics, list):
        return []
    return [metric for metric in metrics if isinstance(metric, dict)]


def _sets_both(metrics: list[dict]) -> bool:
    return any(
        _text(m.get("successCondition")) and _text(m.get("failureCondition"))
        for m in metrics
    )


def _check_template(name: str, template: dict, out: list[Finding]) -> None:
    metrics = _metrics_of(template)
    guard_name = name + MIN_TRAFFIC_SUFFIX
    guard = [m for m in metrics if m.get("name") == guard_name]
    if not _sets_both(guard):
        out.append(
            (
                "minimum traffic",
                f"AnalysisTemplate {name!r} has no metric named {guard_name!r} with"
                " both a successCondition and a failureCondition",
            )
        )
    pinned = ANALYSIS_TEMPLATES[name]
    readers = [
        m
        for m in metrics
        if m.get("name") != guard_name
        and pinned in json.dumps(m.get("provider"), default=str)
    ]
    if not readers:
        out.append(("analysis template", f"{name}: no metric reads {pinned}"))
    elif not _sets_both(readers):
        out.append(
            (
                "analysis template",
                f"AnalysisTemplate {name!r} has no metric reading {pinned} with both"
                " a successCondition and a failureCondition",
            )
        )


def _check_unique_metrics(index: Index, out: list[Finding]) -> None:
    """Argo Rollouts merges the metrics of the referenced templates by name."""
    owners: dict[object, list[str]] = {}
    for name in ANALYSIS_TEMPLATES:
        template = index.get(("AnalysisTemplate", name))
        if template is None:
            continue
        for metric in _metrics_of(template):
            owners.setdefault(metric.get("name"), []).append(name)
    for metric_name, names in owners.items():
        if len(names) > 1:
            out.append(
                (
                    "analysis metric names",
                    f"metric {metric_name!r} is named in AnalysisTemplates"
                    f" {', '.join(repr(n) for n in names)}; Argo Rollouts merges the"
                    " metrics of the referenced templates and needs unique names",
                )
            )


def _check_analysis(canary: dict, where: str, index: Index, out: list[Finding]) -> None:
    listed = _dig(canary, "analysis", "templates")
    listed = listed if isinstance(listed, list) else []
    referenced = {
        item["templateName"]
        for item in listed
        if isinstance(item, dict) and isinstance(item.get("templateName"), str)
    }
    for name in ANALYSIS_TEMPLATES:
        template = index.get(("AnalysisTemplate", name))
        if template is None:
            out.append(
                ("analysis template", f"{name}: no AnalysisTemplate of that name")
            )
        else:
            _check_template(name, template, out)
        if name not in referenced:
            out.append(("analysis template", f"{where} does not reference {name}"))
    _check_unique_metrics(index, out)


OTHER_WORKLOADS = frozenset(("Deployment", "StatefulSet", "DaemonSet"))


def lint_rollout(rollout: dict, index: Index, out: list[Finding]) -> None:
    """Append the findings of one Rollout and its companion resources to ``out``."""
    where = _where(rollout)
    _check_identity(rollout, where, out)
    canary = _check_strategy(rollout, where, out)
    _check_pod(rollout, where, out)
    _check_companions(_service_of(rollout), index, out)
    _check_analysis(canary, where, index, out)


def lint_manifests(
    directory: str | Path, env: str, local_pattern: str | None = None
) -> list[Finding]:
    """Return the findings of the manifests under ``directory`` for ``env``.

    ``local_pattern`` replaces the default local registry pattern (the profile key
    ``images.local_registry_pattern``).

    The zero-downtime baseline applies to every environment; the image, Secret,
    policy and release-file rules follow the environment (ADR-30).
    """
    resources = load_manifests(directory)
    index = _index(resources)
    out: list[Finding] = _release_files(directory)
    out.extend(
        _supply_findings(resources, env, local_pattern or LOCAL_REGISTRY_PATTERN)
    )
    rollouts = [item for item in resources if item["kind"] == "Rollout"]
    if not rollouts:
        return [*out, ("rollout", "no Rollout in the rendered manifests")]
    for rollout in rollouts:
        lint_rollout(rollout, index, out)
    _check_kinds(resources, out)
    return out


def _check_kinds(resources: list[dict], out: list[Finding]) -> None:
    for item in resources:
        if item["kind"] in OTHER_WORKLOADS:
            out.append(("workload", f"{_where(item)} must be an Argo Rollout"))
        if item["kind"] == "Service":
            _check_labels(item, _where(item), out)


# --- images, Secrets, policy kinds, chart parity (Story 2.3) -----------------------

LOCAL_REGISTRY_PATTERN = "k3d-registry.localhost:*/*"
IMAGE_REGISTRY = "ghcr.io/"
DEV_LABEL = "vilna.io/dev-secret"
CHART_REF = "vilna.io/chart-ref"
CHART_DIGEST = "vilna.io/chart-digest"
KYVERNO_GROUP = "kyverno.io"
RELEASE_FILES = ("release.yaml", "release.yml")
_DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")


def _release_files(directory: str | Path) -> list[Finding]:
    root = Path(directory)
    return [
        (
            "release file",
            f"{str(path.relative_to(root))!r} is an App-owned release file",
        )
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name in RELEASE_FILES
    ]


def _images_in(node: Any) -> list[str]:
    """Return every container image under ``node``, of every container kind."""
    found: list[str] = []
    if isinstance(node, dict):
        for key in ("containers", "initContainers", "ephemeralContainers"):
            for item in node.get(key) if isinstance(node.get(key), list) else []:
                image = item.get("image") if isinstance(item, dict) else None
                found.append(image if isinstance(image, str) else "")
        for value in node.values():
            found.extend(_images_in(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_images_in(item))
    return found


def _local_image(image: str, pattern: str) -> bool:
    """Match ``image`` to ``pattern`` so that a ``*`` of the host part stays in it."""
    host, slash, rest = image.partition("/")
    pattern_host, pattern_slash, pattern_rest = pattern.partition("/")
    if not (slash and pattern_slash):
        return False
    return _host_matches(host, pattern_host) and fnmatch.fnmatchcase(rest, pattern_rest)


def _host_matches(host: str, pattern: str) -> bool:
    """Match a host to a pattern whose ``*`` stands for digits only (a port)."""
    regex = r"[0-9]*".join(re.escape(part) for part in pattern.split("*"))
    return re.fullmatch(regex, host) is not None


def _image_finding(image: str, env: str, pattern: str) -> Finding | None:
    if env == "local" and _local_image(image, pattern):
        return None
    if not image.startswith(IMAGE_REGISTRY):
        return ("image registry", f"{image!r} is not an image of {IMAGE_REGISTRY}")
    if not _DIGEST_RE.search(image):
        return ("image digest", f"{image!r} is not pinned by sha256 digest")
    return None


def _where(resource: dict) -> str:
    return f"{resource['kind']} {_dig(resource, 'metadata', 'name')!r}"


def _opaque_data_finding(resource: dict, env: str) -> Finding | None:
    carries = any(
        isinstance(resource.get(key), dict) and resource[key]
        for key in ("data", "stringData")
    )
    if not carries:
        return None
    label = _dig(resource, "metadata", "labels", DEV_LABEL)
    if env == "local" and label == "true":
        return None
    return ("secret", f"{_where(resource)} carries Secret data in the {env} render set")


def _is_kyverno(resource: dict) -> bool:
    version = resource.get("apiVersion")
    group = version.split("/")[0] if isinstance(version, str) else ""
    return group == KYVERNO_GROUP or group.endswith("." + KYVERNO_GROUP)


def _supply_findings(
    resources: list[dict], env: str, pattern: str = LOCAL_REGISTRY_PATTERN
) -> list[Finding]:
    out: list[Finding] = []
    for resource in resources:
        for image in _images_in(resource):
            found = _image_finding(image, env, pattern)
            if found:
                out.append((found[0], f"{found[1]} (in {_where(resource)})"))
        if resource["kind"] == "Secret":
            found = _opaque_data_finding(resource, env)
            if found:
                out.append(found)
        if _is_kyverno(resource):
            out.append(
                (
                    "policy kind",
                    f"{_where(resource)} is of a Kyverno kind, which is refused",
                )
            )
    return out


def _chart_pairs(resources: list[dict]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for resource in resources:
        notes = _dig(resource, "metadata", "annotations")
        if isinstance(notes, dict) and (CHART_REF in notes or CHART_DIGEST in notes):
            pairs.add((str(notes.get(CHART_REF, "")), str(notes.get(CHART_DIGEST, ""))))
    return pairs


def _chart_baseline(charts: dict[str, tuple[str, str]]) -> str:
    """Return the environment whose chart most sets share, ``test`` first on a tie."""
    votes = Counter(charts.values())
    top = max(votes.values())
    return next(
        env for env in ("test", *charts) if env in charts and votes[charts[env]] == top
    )


def compare_charts(sets: dict[str, list[dict]]) -> list[Finding]:
    """Compare the chart reference and chart digest of the render sets.

    The baseline is the chart most sets share (``test`` on a tie); each set that
    differs from it is named, so the odd one out is the one reported. Image digests
    are never compared (NFR-11).
    """
    out: list[Finding] = []
    charts: dict[str, tuple[str, str]] = {}
    for env, resources in sets.items():
        pairs = _chart_pairs(resources)
        if len(pairs) != 1 or "" in next(iter(pairs)):
            out.append(
                ("chart parity", f"{env}: need one chart reference and chart digest")
            )
        else:
            charts[env] = next(iter(pairs))
    if not charts:
        return out
    base_env = _chart_baseline(charts)
    base = charts[base_env]
    for env, (ref, digest) in charts.items():
        if (ref, digest) != base:
            out.append(
                (
                    "chart parity",
                    f"{env}: chart {ref} {digest} differs from {base_env}"
                    f" {base[0]} {base[1]}",
                )
            )
    return out


def _compare_sets(directories: list[str]) -> list[Finding]:
    sets = dict(zip(ENVIRONMENTS, map(load_manifests, directories), strict=True))
    return compare_charts(sets)


def _profile_pattern(path: str | None) -> str | None:
    """Return ``images.local_registry_pattern`` of a profile, or ``None``."""
    if path is None:
        return None
    doc = miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    pattern = _dig(doc, "images", "local_registry_pattern")
    if pattern is not None:
        reason = validate_profile.local_registry_reason(pattern)
        if reason is not None:
            raise ValueError(f"images.local_registry_pattern {reason}")
    return pattern


def _cmd_lint_manifests(args: argparse.Namespace) -> int:
    try:
        pattern = _profile_pattern(args.profile)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(redact(f"ERROR: cannot read the profile: {error}"), file=sys.stderr)
        return 2
    try:
        findings: list[Finding] = []
        if args.directory:
            findings.extend(lint_manifests(args.directory, args.env, pattern))
        if args.compare:
            findings.extend(_compare_sets(args.compare))
    except UnsupportedInput as error:
        print(redact(f"{NOT_RUN}: {error}"))
        return 1
    except OSError as error:
        print(redact(f"ERROR: cannot read manifests: {error}"), file=sys.stderr)
        return 2
    for rule, detail in findings:
        print(redact(f"VIOLATION: {rule}: {detail}"))
    if findings:
        return 1
    print("OK")
    return 0


# --- lint-deploy-diff (Story 2.3) -------------------------------------------------

RELEASE_PATH = "deploy/chart/release.yaml"
REF_PATH = "deploy/prod"
VERSIONS_PATH = "platform/versions.yaml"
LIBRARY_CHART = "vilna-service"
OPENERS = ("agent", "app")
SCOPES = ("test", "prod")
WRAPPERS = ("addons", "add-ons", "versions", "platform", "charts")
_GIT_RE = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
_FILE_RE = re.compile(r"^(?:\+\+\+ b|--- a)/(\S+)$")
_FLAG_FILE_RE = re.compile(r"^deploy/flags/(?:test|prod)\.yaml$")
_KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_.-]+):(?:\s+(\S.*))?$")
_HUNK_HEAD_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@(?: (.*))?$")
_SEQ_RE = re.compile(r"^\s*-(?:\s|$)")
PIN_FIELDS = ("version", "chart", "tag", "digest")
UNKNOWN_SCOPE = "unknown"


def _unparsed_header(line: str) -> bool:
    """Return whether ``line`` is a ``diff --git`` header ``_GIT_RE`` cannot read."""
    return line.startswith("diff --git ") and _GIT_RE.match(line) is None


def _diff_files(lines: list[str]) -> list[str]:
    """Return the sorted paths a unified diff touches."""
    paths: set[str] = set()
    in_header = True  # a headerless diff is still read, then refused by the caller
    for line in lines:
        git = _GIT_RE.match(line)
        if git:
            paths.update(git.groups())
            in_header = True
        elif _HUNK_HEAD_RE.match(line):
            in_header = False
        elif in_header:
            named = _FILE_RE.match(line)
            if named:
                paths.add(named.group(1))
    return sorted(paths)


def _is_ref(path: str) -> bool:
    return path == REF_PATH or path.startswith(REF_PATH + "/")


def _app_shape_ok(path: str) -> bool:
    return (
        path == RELEASE_PATH or _is_ref(path) or _FLAG_FILE_RE.match(path) is not None
    )


def _path_scope(path: str) -> str | None:
    """Return ``test`` or ``prod`` when a segment of ``path`` names the environment."""
    for part in re.split(r"[/.\-_]", path):
        if part in SCOPES:
            return part
    return None


def _key_of(text: str) -> tuple[int, str, str | None] | None:
    """Return ``(indent, key, value)`` of a ``key:`` line of YAML, or ``None``."""
    match = _KEY_RE.match(text)
    if not match:
        return None
    return len(match.group(1)), match.group(2), match.group(3)


def _climb(stack: list[tuple[int, str]], text: str) -> list[tuple[int, str]]:
    """Return the enclosing keys after the YAML line ``text``."""
    parsed = _key_of(text)
    if not parsed:
        return stack
    indent, key, value = parsed
    stack = [item for item in stack if item[0] < indent]
    return stack if value is not None else [*stack, (indent, key)]


def _seed(
    context: str, head: list[str] | None, start: int
) -> tuple[list[tuple[int, str]], bool]:
    """Return the enclosing keys at the start of a hunk and whether they are known.

    They come from the head file when there is one, else from the section text of
    the hunk header; a hunk that starts below the first line with neither shows
    nothing about its scope.
    """
    if head is not None:
        stack: list[tuple[int, str]] = []
        for text in head[: max(start - 1, 0)]:
            stack = _climb(stack, text)
        return stack, True
    return _climb([], context), bool(context) or start <= 1


def _pin_of(
    stack: list[tuple[int, str]], key: str, known: bool
) -> tuple[str, str | None]:
    """Return the add-on and the scope of a changed ``key: value`` line."""
    path = [name for _, name in stack] + [key]
    addon = next((name for name in path if name not in SCOPES + WRAPPERS), key)
    scope = next((name for name in path if name in SCOPES), None)
    return addon, scope if scope or known else UNKNOWN_SCOPE


def _changed_pin(
    stack: list[tuple[int, str]], text: str, known: bool
) -> list[tuple[str, str | None]]:
    """Return the pin a changed ``key: value`` line makes, if it is one."""
    indent, key, value = _key_of(text) or (0, "", None)
    if value is None:
        return []
    above = [item for item in stack if item[0] < indent]
    return [_pin_of(above, key, known)]


def _pin_changes(
    lines: list[str], head: list[str] | None = None
) -> list[tuple[str, str | None]]:
    """Return ``(add-on, scope)`` for each changed pin line of ``versions.yaml``.

    The enclosing keys of a changed line come from the hunk lines before it, and
    each hunk starts from the keys that enclose it: the head file, or the section
    text of its header. The add-on is the key of the line, or its parent when the
    key is a pin field such as ``version``; the scope is ``test`` or ``prod`` when
    an enclosing key says so, and ``unknown`` when nothing shows it.
    """
    stack: list[tuple[int, str]] = []
    known = True
    found: list[tuple[str, str | None]] = []
    for line in lines:
        hunk = _HUNK_HEAD_RE.match(line)
        if hunk:
            stack, known = _seed(hunk.group(2) or "", head, int(hunk.group(1)))
        elif line[:1] in (" ", "+", "-") and _key_of(line[1:]):
            if line[0] != " ":
                found.extend(_changed_pin(stack, line[1:], known))
            stack = _climb(stack, line[1:])
    return found


def _versions_lines(lines: list[str]) -> list[str]:
    """Return the lines of the ``platform/versions.yaml`` section of a diff."""
    out: list[str] = []
    inside = False
    for line in lines:
        git = _GIT_RE.match(line)
        if git:
            inside = git.group(2) == VERSIONS_PATH
        elif inside:
            out.append(line)
    return out


def _library_scopes(lines: list[str]) -> set[str]:
    """Return the environments whose files change a ``vilna-service`` reference."""
    scopes: set[str] = set()
    path = ""
    for line in lines:
        git = _GIT_RE.match(line)
        if git:
            path = git.group(2)
        elif line[:1] in ("+", "-") and line[:3] not in ("+++", "---"):
            scope = _path_scope(path)
            if scope and LIBRARY_CHART in line:
                scopes.add(scope)
    return scopes


def _has_sequence(lines: list[str], head: list[str] | None) -> bool:
    """Return whether ``versions.yaml`` shows a list item, so add-ons are entries."""
    texts = list(head or [])
    for line in lines:
        hunk = _HUNK_HEAD_RE.match(line)
        if hunk:
            texts.append(hunk.group(2) or "")
        elif line[:1] in (" ", "+", "-"):
            texts.append(line[1:])
    return any(_SEQ_RE.match(text) for text in texts)


def _head_versions(head: str | None) -> list[str] | None:
    if head is None:
        return None
    return (Path(head) / VERSIONS_PATH).read_text(encoding="utf-8").splitlines()


def _readability_findings(
    changes: list[tuple[str, str | None]],
    versions: list[str],
    head_lines: list[str] | None,
) -> list[Finding]:
    """Refuse a changed pin whose add-on cannot be read reliably."""
    out: list[Finding] = []
    if changes and _has_sequence(versions, head_lines):
        out.append(
            (
                "staging order",
                f"{VERSIONS_PATH} lists add-ons as sequence entries; "
                "the add-on of a changed pin cannot be read, so the diff is refused",
            )
        )
    unreadable = sorted({name for name, _ in changes if name in PIN_FIELDS})
    if unreadable:
        out.append(
            (
                "staging order",
                f"cannot tell the add-on of a changed {', '.join(unreadable)} line",
            )
        )
    return out


def _addon_findings(
    addons: list[str], changes: list[tuple[str, str | None]]
) -> list[Finding]:
    out: list[Finding] = []
    if len(addons) > 1:
        out.append(
            (
                "staging order",
                f"more than one add-on pin in one diff: {', '.join(addons)}",
            )
        )
    for addon in addons:
        scopes = {scope for name, scope in changes if name == addon}
        if UNKNOWN_SCOPE in scopes:
            out.append(
                (
                    "staging order",
                    f"cannot tell the scope of add-on {addon}; pass --head",
                )
            )
        elif scopes >= set(SCOPES):
            out.append(
                ("staging order", f"add-on {addon} changes in test and prod at once")
            )
    return out


def _staging_findings(lines: list[str], head: str | None = None) -> list[Finding]:
    versions = _versions_lines(lines)
    try:
        head_lines = _head_versions(head)
    except (OSError, UnicodeDecodeError) as error:
        return [("staging order", f"cannot read {VERSIONS_PATH} of the head: {error}")]
    changes = _pin_changes(versions, head_lines)
    addons = sorted({addon for addon, _ in changes})
    out = _readability_findings(changes, versions, head_lines)
    out.extend(_addon_findings(addons, changes))
    if _library_scopes(lines) >= set(SCOPES):
        out.append(
            (
                "staging order",
                f"{LIBRARY_CHART} chart reference changes in test and prod at once",
            )
        )
    return out


_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_TOP_KEY_RE = re.compile(r"^[^\s#][^:]*:")
Hunk = tuple[list[str], set[int], set[int]]


def _flag_hunks(lines: list[str]) -> dict[str, list[Hunk]]:
    """Return the post-image, changed line numbers and added post-image indexes."""
    found: dict[str, list[Hunk]] = {}
    path, inside, number = "", False, 0
    for line in lines:
        git = _GIT_RE.match(line)
        hunk = _HUNK_RE.match(line)
        if git:
            path, inside = git.group(2), False
        elif hunk:
            inside, number = _FLAG_FILE_RE.match(path) is not None, int(hunk.group(1))
            if inside:
                found.setdefault(path, []).append(([], set(), set()))
        elif inside and line[:1] in (" ", "+", "-"):
            post, changed, added = found[path][-1]
            if line[0] != " ":
                changed.add(number)
            if line[0] == "+":
                added.add(len(post))
            if line[0] != "-":
                post.append(line[1:])
                number += 1
    return found


def _key_at(text: list[str], number: int) -> str | None:
    """Return the top-level key of the flag that holds line ``number`` of ``text``."""
    for line in reversed(text[:number]):
        if _TOP_KEY_RE.match(line):
            return line.split(":", 1)[0].strip().strip("'\"")
    return None


def _post_doc(text: str) -> Any:
    doc = miniyaml.loads(text)
    return doc if isinstance(doc, dict) else None


def _hunk_flags(
    post: list[str], changed: set[int], added: set[int]
) -> tuple[Any, list[str]]:
    """Return the parsed post-image of one hunk and the flags it changes.

    A hunk is judged alone only when every flag it shows is a one-line scalar. A
    flag with a body (variations, rules, a code default) may continue beyond the
    hunk with targeting rules that still serve the treatment, so a hunk that shows
    an indented line is refused and the caller must pass ``--head``. Only the flags
    of added lines are judged; a flag shown as unchanged context is not. A hunk
    that only removes lines names no flag and is refused too.
    """
    body = [line for line in post if line.strip()]
    if not added or any(line[:1] in (" ", "-", "#") for line in body):
        return None, []
    doc = _post_doc("\n".join(post))
    if doc is None:
        return None, []
    keys = (post[index].split(":", 1)[0].strip().strip("'\"") for index in added)
    return doc, [key for key in dict.fromkeys(keys) if key in doc]


def _flags_from_head(path: str, hunks: list[Hunk], head: str) -> tuple[Any, list[str]]:
    text = (Path(head) / path).read_text(encoding="utf-8")
    numbers = sorted({n for _, changed, _ in hunks for n in changed})
    keys = [_key_at(text.splitlines(), number) for number in numbers]
    names = list(dict.fromkeys(key for key in keys if key))
    if None in keys:
        return None, []
    return _post_doc(text), names


def _kill_findings(path: str, doc: dict, key: str) -> list[Finding]:
    from flag_files import kill_shape_findings  # deferred: flag_files imports us

    env = Path(path).stem
    return [
        ("app shape", f"{path}: {name}: {detail}")
        for _, name, detail in kill_shape_findings(doc, env, key)
    ]


def _flag_file_findings(
    path: str, hunks: list[Hunk], head: str | None
) -> list[Finding]:
    """Refuse an App change of a flag file unless each touched flag is killed."""
    try:
        if head is not None:
            parts = [_flags_from_head(path, hunks, head)]
        else:
            parts = [_hunk_flags(*hunk) for hunk in hunks]
    except (OSError, UnicodeDecodeError, miniyaml.YamlError) as error:
        return [("app shape", f"{path}: cannot read the flag file: {error}")]
    out: list[Finding] = []
    for doc, keys in parts:
        if doc is None:
            out.append(
                ("app shape", f"{path}: cannot tell which flag changes; pass --head")
            )
        for key in keys:
            out.extend(_kill_findings(path, doc, key))
    return out


def _app_findings(
    lines: list[str], files: list[str], head: str | None
) -> list[Finding]:
    out: list[Finding] = []
    if not files:
        out.append(("app shape", "the diff changes no file"))
    for path in files:
        if not _app_shape_ok(path):
            out.append(
                ("app shape", f"{path}: not the release file, a ref or a flag file")
            )
    flag_hunks = _flag_hunks(lines)
    if flag_hunks and RELEASE_PATH in files:
        out.append(
            (
                "app shape",
                "a release file change and a flag file change are two shapes; "
                "open them in separate pull requests",
            )
        )
    for path, hunks in flag_hunks.items():
        out.extend(_flag_file_findings(path, hunks, head))
    return out


def _agent_findings(
    lines: list[str], files: list[str], head: str | None
) -> list[Finding]:
    out: list[Finding] = []
    for path in files:
        if path == RELEASE_PATH or _is_ref(path):
            out.append(
                ("release file is App-owned", f"{path}: the agent never edits it")
            )
    out.extend(_staging_findings(lines, head))
    out.extend(_plan_findings(_hunk_sections(lines), head))
    return out


# --- platform kinds of lint-deploy-diff (Story 8.21) ------------------------------

CATALOG_PATH = (
    Path(__file__).resolve().parents[1] / "contract" / "component-catalog.yml"
)
PLAN_RULE = "upgrade plan"
MAX_CONCURRENCY = 1
_PLAN_KIND_RE = re.compile(r"^\s*kind:\s*Plan\s*$")
_PLAN_VERSION_RE = re.compile(r"^\s*version:\s*[\"']?(v?(\d+)\.(\d+)[^\"'\s]*)")
_CONCURRENCY_RE = re.compile(r"^\s*concurrency:\s*[\"']?(\d+)")
_DOC_SEP_RE = re.compile(r"^---\s*$")
_SPEC_RE = re.compile(r"^spec:\s*(#.*)?$")
YAML_SUFFIXES = (".yaml", ".yml")


def _hunk_sections(lines: list[str]) -> dict[str, list[str]]:
    """Return the hunk lines of each file (by its new path) of a unified diff."""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    inside = False
    for line in lines:
        git = _GIT_RE.match(line)
        if git:
            current, inside = sections.setdefault(git.group(2), []), False
        elif _HUNK_HEAD_RE.match(line):
            inside = True
        elif inside and current is not None and line[:1] in (" ", "+", "-"):
            current.append(line)
    return sections


def _head_lines(head: str | None, path: str) -> list[str] | None:
    """Return the lines of ``path`` in the head checkout, or ``None`` without them."""
    if head is None:
        return None
    try:
        return (Path(head) / path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def _values(lines: list[str], mark: str, pattern: re.Pattern[str]) -> list[re.Match]:
    return [m for t in lines if t[:1] == mark and (m := pattern.match(t[1:]))]


def _split_documents(lines: list[str], offset: int = 0) -> list[list[str]]:
    """Split lines at each ``---`` line; ``offset`` skips a diff marker column."""
    docs: list[list[str]] = [[]]
    for line in lines:
        if _DOC_SEP_RE.match(line[offset:]):
            docs.append([])
        else:
            docs[-1].append(line)
    return docs


def _skip_findings(path: str, lines: list[str]) -> list[Finding]:
    """Refuse a ``version`` that moves a different major or more than one minor.

    Either direction counts: a downgrade of several minors is as unsupported as a skip.
    The old and new pins are paired inside one YAML document, never across documents.
    """
    out: list[Finding] = []
    for doc in _split_documents(lines, 1):
        old = _values(doc, "-", _PLAN_VERSION_RE)
        new = _values(doc, "+", _PLAN_VERSION_RE)
        for before, after in zip(old, new, strict=False):
            major, minor = (
                int(after.group(2)) - int(before.group(2)),
                int(after.group(3)) - int(before.group(3)),
            )
            if major != 0 or abs(minor) > 1:
                out.append(
                    (
                        PLAN_RULE,
                        f"{path}: version {before.group(1)} to {after.group(1)} "
                        "moves more than one minor version from the previous pin",
                    )
                )
    return out


def _spec_lines(doc: list[str]) -> list[str]:
    """Return the indented lines under the top-level ``spec:`` key of a document."""
    out: list[str] = []
    inside = False
    for text in doc:
        if _SPEC_RE.match(text):
            inside = True
        elif inside and text[:1] in (" ", "\t"):
            out.append(text)
        elif text.strip() and not text.lstrip().startswith("#"):
            inside = False
    return out


def _concurrency_findings(path: str, post: list[str]) -> list[Finding]:
    """Refuse a ``concurrency`` above one in the ``spec`` of a ``Plan`` document."""
    return [
        (
            PLAN_RULE,
            f"{path}: concurrency {match.group(1)} is above the limit "
            f"{MAX_CONCURRENCY}",
        )
        for doc in _split_documents(post)
        if any(_PLAN_KIND_RE.match(t) for t in doc)
        for text in _spec_lines(doc)
        if (match := _CONCURRENCY_RE.match(text))
        and int(match.group(1)) > MAX_CONCURRENCY
    ]


def _plan_findings(sections: dict[str, list[str]], head: str | None) -> list[Finding]:
    """Check each system-upgrade-controller ``Plan`` the diff changes (FR-48).

    A file is a ``Plan`` when its head file or its hunk lines carry ``kind: Plan``.
    The version of each ``Plan`` may move one minor of the previous pin, and the
    concurrency of the post-change file may not exceed one.
    """
    out: list[Finding] = []
    for path, lines in sections.items():
        if not path.endswith(YAML_SUFFIXES):
            continue
        whole = _head_lines(head, path)
        post = whole or [t[1:] for t in lines if t[:1] in (" ", "+")]
        if not any(_PLAN_KIND_RE.match(t) for t in post + [t[1:] for t in lines]):
            continue
        out.extend(_skip_findings(path, lines))
        out.extend(_concurrency_findings(path, post))
    return out


def classify_diff(
    lines: list[str], catalog: str | Path
) -> tuple[list[str], list[Finding]]:
    """Classify the files of a diff by catalog component and kind.

    Returns the ``COMPONENT`` lines (one for each owning component, with its kinds
    and its changed files) and one ``unowned`` finding for each file that no
    component owns and no non-component glob allows: the input of the ``CQ-n``
    lens row. A docs-only diff has no line and no finding.
    """
    box = component_catalog._selectable(str(catalog), ())  # noqa: SLF001
    owned, unowned = component_catalog._classify(  # noqa: SLF001
        box, _diff_files(lines)
    )
    found = [
        f"COMPONENT: {box.rows[i]['id']} kinds={','.join(box.rows[i]['kinds']) or '-'} "
        f"files={','.join(sorted(owned[i]))}"
        for i in sorted(owned)
    ]
    return found, [
        ("unowned", f"{path}: no catalog component owns it") for path in unowned
    ]


def lint_deploy_diff(
    lines: list[str], opener: str, head: str | None = None
) -> list[Finding]:
    """Return the ownership findings of a platform repository diff.

    ``head`` is the directory of the head checkout; an App change of a flag file
    is then judged on the whole file, not on the hunks alone, and the scope of an
    add-on pin is read from ``platform/versions.yaml`` of the checkout.
    """
    files = _diff_files(lines)
    out: list[Finding] = []
    if files and not any(_GIT_RE.match(line) for line in lines):
        out.append(("diff format", "the diff has no diff --git headers; use git diff"))
    elif any(_unparsed_header(line) for line in lines):
        out.append(
            ("diff format", "a diff --git header has a quoted or spaced path; refused")
        )
    judge = _agent_findings if opener == "agent" else _app_findings
    return out + judge(lines, files, head)


def _cmd_lint_deploy_diff(args: argparse.Namespace) -> int:
    try:
        lines = Path(args.diff).read_text(encoding="utf-8").splitlines()
        Path(args.body).read_text(encoding="utf-8")  # reserved; checked readable
    except (OSError, UnicodeDecodeError) as error:
        print(f"ERROR: cannot read the input: {error}", file=sys.stderr)
        return 2
    findings = lint_deploy_diff(lines, args.opener, args.head)
    try:
        components, unowned = classify_diff(lines, args.catalog or CATALOG_PATH)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ERROR: cannot read the catalog: {error}", file=sys.stderr)
        return 2
    for line in components:
        print(line)
    # Without --catalog the shipped catalog still classifies the diff (the CQ-n
    # input); only an explicit --catalog turns an unowned file into a violation.
    if args.catalog:
        findings = findings + unowned
    for rule, detail in findings:
        print(f"VIOLATION: {rule}: {detail}")
    if findings:
        return 1
    print("OK")
    return 0


# --- lint-makefile and check-last-line (Story 2.4) --------------------------------

LAST_LINE_STATUSES = ("ok", "failed")
ISOLATED_KUBECONFIG = "target/do-sdlc/kubeconfig-local.yaml"
LOCAL_CONTEXT_PREFIX = "k3d-"
INCLUDE_WORDS = ("include", "-include", "sinclude")
STACK_RULES = ("stack target", "stack help")
LINT_BYTES = 1_000_000
KUBECONFIG_VARIABLES = ("$KUBECONFIG", "$$KUBECONFIG", "${KUBECONFIG}", "$(KUBECONFIG)")
_TARGET_RE = re.compile(
    r"^([A-Za-z0-9_./-]+(?:[ \t]+[A-Za-z0-9_./-]+)*)[ \t]*::?(?![:=])(.*)$"
)
_HELP_RE = re.compile(r"##\s*\S")
_SCRIPT_RE = re.compile(r"^[A-Za-z0-9_./-]+\.(?:sh|bash|py)$")
_KUBECONFIG_RE = re.compile(r"(?:\bKUBECONFIG\s*[:?+]?=|--kubeconfig(?:=|\s+))\s*(\S+)")
_CONTEXT_RE = re.compile(r"(?:--(?:kube-)?context(?:=|\s+)|use-context\s+)(\S+)")
_CRED_PATH_RE = re.compile(
    r"(?:~|\$\{?HOME\}?)?/?\.(?:kube|pulumi|aws)(?:/|\b)"
    r"|/credentials(?:\.\w+)?\b|\bcredentials\.(?:json|ya?ml|toml|ini)\b"
)
_COMMAND_SPLIT_RE = re.compile(r"[;&|()`]")
PULUMI_VERBS = ("up", "destroy", "login")
Source = tuple[Path, list[str]]


def check_last_line(text: str) -> list[Finding]:
    """Check the last JSON line of a stack command against the contract."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return [("last line", "no output line to check")]
    try:
        doc = json.loads(lines[-1])
    except ValueError:
        return [("last line", "the last line is not JSON")]
    if not isinstance(doc, dict):
        return [("last line", "the last line is not a JSON object")]
    out: list[Finding] = []
    for key in LAST_LINE_KEYS:
        if key not in doc:
            out.append(("last line", f"missing key {key!r}"))
    for key in sorted(set(doc) - set(LAST_LINE_KEYS)):
        out.append(("last line", f"unknown key {key!r}"))
    _last_line_values(doc, out)
    return out


def _last_line_values(doc: dict, out: list[Finding]) -> None:
    checks = (
        ("command", STACK_COMMANDS, "command"),
        ("status", LAST_LINE_STATUSES, "status"),
    )
    for key, allowed, label in checks:
        if key in doc and doc[key] not in allowed:
            out.append(("last line", f"{label} {doc[key]!r} is not in {list(allowed)}"))
    services = doc.get("services", [])
    if not isinstance(services, list) or not all(isinstance(s, str) for s in services):
        out.append(("last line", "services is not a list of strings"))


def _runs_pulumi(line: str) -> bool:
    """Return whether a command of ``line`` runs ``pulumi`` with up, destroy or login.

    Global flags and their values may stand between ``pulumi`` and the verb
    (``pulumi -s prod up``), so any later word of the same command counts.
    """
    for command in _COMMAND_SPLIT_RE.split(line):
        words = [word.strip("'\"").lstrip("@+-") for word in command.split()]
        for index, word in enumerate(words):
            if word.rsplit("/", 1)[-1] == "pulumi":
                if any(later in PULUMI_VERBS for later in words[index + 1 :]):
                    return True
    return False


def _include_of(line: str) -> list[str]:
    words = line.split()
    if words and words[0] in INCLUDE_WORDS:
        return words[1:]
    return []


def _script_words(line: str, recipe: bool) -> list[str]:
    """Return the words of a recipe or script line that may name a file."""
    if recipe and not line.startswith("\t"):
        return []
    words = [word.strip("'\"@-") for word in line.split()]
    return [word.removeprefix("./") for word in words if word and "$" not in word]


def _read_source(path: Path) -> tuple[list[str] | None, str | None]:
    """Return ``(lines, problem)``; at most ``LINT_BYTES`` are read."""
    try:
        with path.open("rb") as handle:
            raw = handle.read(LINT_BYTES + 1)
    except OSError as error:
        return None, f"cannot be read ({error.strerror or 'error'})"
    text = raw[:LINT_BYTES].decode("utf-8", "replace")
    return text.splitlines(), (
        "is larger than 1 MB and was read in part" if len(raw) > LINT_BYTES else None
    )


class _Scan:
    """Walk a Makefile, its includes and the scripts it names, like make would.

    Every name resolves against the directory of the Makefile, the working
    directory of make. A file that cannot be scanned is a finding, so the lint
    fails closed.
    """

    def __init__(self, makefile: Path, scripts: bool) -> None:
        self.root = makefile.absolute().parent.resolve()
        self.scripts = scripts
        self.sources: list[Source] = []
        self.unscanned: list[Finding] = []
        self.seen: set[Path] = set()
        self.queue: list[tuple[Path, bool]] = [(makefile.absolute().resolve(), False)]

    def run(self) -> None:
        while self.queue:
            path, is_script = self.queue.pop(0)
            if path not in self.seen:
                self.seen.add(path)
                self._read(path, is_script)

    def _read(self, path: Path, is_script: bool) -> None:
        lines, problem = _read_source(path)
        if problem:
            self._unscanned(path, problem)
        if lines is None:
            return
        self.sources.append((path, lines))
        for line in lines:
            self._follow(line, is_script)

    def _follow(self, line: str, is_script: bool) -> None:
        if line.lstrip().startswith("#"):
            return
        for word in _include_of(line):
            self._include(word)
        if self.scripts:
            for word in _script_words(line, recipe=not is_script):
                self._script(word)

    def _unscanned(self, path: Path | str, reason: str) -> None:
        name = path.name if isinstance(path, Path) else path
        self.unscanned.append(("not scanned", f"{name} {reason}"))

    def _include(self, word: str) -> None:
        if "$" in word:
            self._unscanned(word, "names a variable and was not followed")
            return
        pattern = word.removeprefix("./")
        if not any(mark in pattern for mark in "*?["):
            self._enqueue(word, self.root / pattern, True, include=True)
        elif pattern.startswith("/"):
            self._unscanned(word, "is outside the Makefile directory")
        else:
            for match in sorted(self.root.glob(pattern)):
                self._enqueue(word, match, True, include=True)

    def _script(self, word: str) -> None:
        self._enqueue(word, self.root / word, always=_SCRIPT_RE.match(word) is not None)

    def _enqueue(
        self, word: str, candidate: Path, always: bool, include: bool = False
    ) -> None:
        try:
            resolved = candidate.resolve()
            found = resolved.is_file()
        except (OSError, RuntimeError, ValueError):
            found = False  # a word that cannot be a file name, such as a very long one
        if not found:
            return
        if resolved.is_relative_to(self.root):
            self.queue.append((resolved, not include))
        elif always:
            self._unscanned(word, "is outside the Makefile directory")


def _makefile_sources(path: Path, scripts: bool) -> tuple[list[Source], list[Finding]]:
    """Return the files a Makefile pulls in, and findings for files not scanned."""
    scan = _Scan(path, scripts)
    scan.run()
    return scan.sources, scan.unscanned


def _stack_findings(sources: list[Source]) -> list[Finding]:
    helped: dict[str, bool] = {}
    for _, lines in sources:
        for line in lines:
            match = _TARGET_RE.match(line)
            if match:
                has_help = _HELP_RE.search(match.group(2)) is not None
                for name in match.group(1).split():
                    helped[name] = helped.get(name, False) or has_help
    out: list[Finding] = []
    for name in STACK_COMMANDS:
        if name not in helped:
            out.append(("stack target", f"missing target {name}"))
        elif not helped[name]:
            out.append(("stack help", f"target {name} has no ## help comment"))
    return out


def _strip(value: str) -> str:
    return value.strip("'\"")


def _line_isolation_rules(line: str) -> list[Finding]:
    out: list[Finding] = []
    for match in _KUBECONFIG_RE.finditer(line):
        value = _strip(match.group(1))
        if value not in KUBECONFIG_VARIABLES and not value.endswith(
            ISOLATED_KUBECONFIG
        ):
            out.append(("kubeconfig", f"{match.group(1)} is not {ISOLATED_KUBECONFIG}"))
    for match in _CONTEXT_RE.finditer(line):
        if not _strip(match.group(1)).startswith(LOCAL_CONTEXT_PREFIX):
            out.append(("context", f"{match.group(1)} is not a k3d-* context"))
    if _CRED_PATH_RE.search(line):
        out.append(("credential path", "names a kube, pulumi, aws or credentials file"))
    if _runs_pulumi(line):
        out.append(("pulumi", "runs pulumi up, destroy or login"))
    return out


def _isolation_findings(sources: list[Source], root: Path) -> list[Finding]:
    out: list[Finding] = []
    for path, lines in sources:
        name = (
            path.relative_to(root).as_posix()
            if path.is_relative_to(root)
            else path.name
        )
        for number, line in enumerate(lines, start=1):
            if line.lstrip().startswith("#"):
                continue
            out.extend(
                (rule, f"{name}:{number}: {detail}")
                for rule, detail in _line_isolation_rules(line)
            )
    return out


def lint_makefile(path: str | Path, credentials: bool = False) -> list[Finding]:
    """Check the four stack targets, and with ``credentials`` the credential rules.

    A Makefile that is a symlink is read through the link. Raises ``OSError`` or
    ``UnicodeDecodeError`` when the Makefile cannot be read.
    """
    makefile = Path(path)
    makefile.read_text(encoding="utf-8")
    sources, unscanned = _makefile_sources(makefile, scripts=credentials)
    out = _stack_findings(sources)
    if credentials:
        root = makefile.absolute().parent.resolve()
        out += _isolation_findings(sources, root) + unscanned
    return out


def _report(findings: list[Finding], ok: str) -> int:
    for rule, detail in findings:
        print(redact(f"VIOLATION: {rule}: {detail}"))
    if findings:
        return 1
    print(ok)
    return 0


def _cmd_lint_makefile(args: argparse.Namespace) -> int:
    try:
        findings = lint_makefile(args.makefile, args.credentials)
    except (OSError, UnicodeDecodeError) as error:
        print(f"ERROR: cannot read {args.makefile}: {error}", file=sys.stderr)
        return 2
    return _report(findings, "OK")


def _cmd_check_last_line(args: argparse.Namespace) -> int:
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"ERROR: cannot read {args.file}: {error}", file=sys.stderr)
        return 2
    return _report(check_last_line(text), "OK")


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        findings = validate_file(args.file)
    except (OSError, UnicodeDecodeError) as error:
        print(f"ERROR: cannot read {args.file}: {error}", file=sys.stderr)
        return 2
    for rule, detail in findings:
        print(f"VIOLATION: {rule}: {detail}")
    if findings:
        return 1
    print("VALID")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the platform contract.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="validate a contract file")
    check.add_argument("file", help="path of platform-contract.yml")
    check.set_defaults(func=_cmd_validate)
    lint = commands.add_parser("lint-manifests", help="lint rendered manifests")
    lint.add_argument(
        "directory", nargs="?", help="directory of rendered YAML manifests"
    )
    lint.add_argument(
        "--env",
        choices=ENVIRONMENTS,
        help="environment of DIR; required with DIR, unused by --compare alone",
    )
    lint.add_argument(
        "--compare",
        nargs=3,
        metavar=("LOCAL", "TEST", "PROD"),
        help="render set directories of local, test and prod (chart parity)",
    )
    lint.add_argument(
        "--profile", help="profile file; its images.local_registry_pattern is used"
    )
    lint.set_defaults(func=_cmd_lint_manifests)
    deploy = commands.add_parser("lint-deploy-diff", help="check a deploy diff")
    deploy.add_argument("diff", help="unified diff of the pull request")
    deploy.add_argument("--opener", required=True, choices=OPENERS)
    deploy.add_argument("--body", required=True, help="file with the pull request body")
    deploy.add_argument(
        "--head",
        help="head checkout directory (judges flag files and pin scopes whole)",
    )
    deploy.add_argument(
        "--catalog",
        nargs="?",
        const=str(CATALOG_PATH),
        help="catalog file (default: the shipped catalog); also prints COMPONENT lines",
    )
    deploy.set_defaults(func=_cmd_lint_deploy_diff)
    make = commands.add_parser("lint-makefile", help="check the stack targets")
    make.add_argument("makefile", help="path of the Makefile")
    make.add_argument(
        "--credentials",
        action="store_true",
        help="also check the Makefile, its includes and recipe scripts for credentials",
    )
    make.set_defaults(func=_cmd_lint_makefile)
    last = commands.add_parser(
        "check-last-line", help="check a stack command's last line"
    )
    last.add_argument("file", help="file with the captured output of a stack command")
    last.set_defaults(func=_cmd_check_last_line)
    args = parser.parse_args(argv)
    if args.command == "lint-manifests" and not (args.directory or args.compare):
        parser.error("lint-manifests needs a directory or --compare")
    if args.command == "lint-manifests" and args.directory and not args.env:
        parser.error("lint-manifests with a directory needs --env")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
