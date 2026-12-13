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
a ``min-traffic`` metric that carries an ``inconclusiveCondition`` and a metric
that reads its recording rule). Exit 0 prints ``OK``; exit 1 prints one
``VIOLATION: <rule>: <detail>`` line per finding. A document the reader cannot
parse (an anchor, a tag, an alias) prints ``not run (unsupported input)`` and
exits 1, never a pass. Exit 2 means the directory cannot be read. A Deployment,
StatefulSet or DaemonSet is a finding, because only a Rollout carries the
baseline. The image, Secret, policy and chart-parity rules follow in Story 2.3.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402

__all__ = [
    "ANALYSIS_TEMPLATES",
    "ENVIRONMENTS",
    "FLAG_PATTERN",
    "LADDER",
    "RECORDING_RULES",
    "flag_key_valid",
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
MIN_TRAFFIC_METRIC = "min-traffic"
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
        raise UnsupportedInput(f"{name}: {error}") from error
    for document in documents:
        if not isinstance(document, dict) or not _text(document.get("kind")):
            raise UnsupportedInput(f"{name}: a document is not a resource with a kind")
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
            out.append(("label", f"{where}: missing label {label}"))


def _service_of(rollout: dict) -> str:
    """Return the service name: the name label, else the Rollout name."""
    label = _dig(rollout, "metadata", "labels", SERVICE_LABEL)
    return label if _text(label) else str(_dig(rollout, "metadata", "name"))


def _check_identity(rollout: dict, where: str, out: list[Finding]) -> None:
    _check_labels(rollout, where, out)
    service = _dig(rollout, "metadata", "labels", SERVICE_LABEL)
    if _text(service) and service != _dig(rollout, "metadata", "name"):
        out.append(("rollout name", f"{where}: name differs from service {service!r}"))


def _check_strategy(rollout: dict, where: str, out: list[Finding]) -> dict:
    """Check the canary strategy and return the canary mapping (empty if absent)."""
    canary = _dig(rollout, "spec", "strategy", "canary")
    if not isinstance(canary, dict):
        out.append(("rollout strategy", f"{where}: strategy is not canary"))
        canary = {}
    else:
        surge = canary.get("maxUnavailable")
        if not (_is_int(surge) and surge == 0):
            out.append(
                ("max unavailable", f"{where}: maxUnavailable is {surge!r}, not 0")
            )
    replicas = _dig(rollout, "spec", "replicas")
    if not _at_least(replicas, MIN_REPLICAS):
        out.append(
            ("replicas", f"{where}: replicas is {replicas!r}, need {MIN_REPLICAS}")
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
            out.append((rule, f"{where}: container {name} has no {key}"))
    hook = _dig(container, "lifecycle", "preStop")
    drain = _sleep_seconds(hook)
    if drain is None:
        out.append(("prestop", f"{where}: container {name} has no preStop sleep"))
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
        out.append(("containers", f"{where}: the pod template has no container"))
        drains = [0]
    else:
        drains = [_check_container(item, where, out) for item in containers]
    drain = max(drains)
    grace = pod.get("terminationGracePeriodSeconds")
    if not _at_least(grace, drain + 1):
        out.append(
            (
                "grace period",
                f"{where}: terminationGracePeriodSeconds {grace!r} is not longer"
                f" than the drain of {drain}s",
            )
        )
    if not _spread_ok(pod.get("topologySpreadConstraints")):
        out.append(
            (
                "topology spread",
                f"{where}: no {SPREAD_POLICY} spread over {SPREAD_KEY}",
            )
        )


def _check_companions(service: str, index: Index, out: list[Finding]) -> None:
    for rule, kind in COMPANIONS:
        if (kind, service) not in index:
            out.append((rule, f"{service}: no {kind} named {service}"))


def _metrics_of(template: dict) -> list[dict]:
    metrics = _dig(template, "spec", "metrics")
    if not isinstance(metrics, list):
        return []
    return [metric for metric in metrics if isinstance(metric, dict)]


def _check_template(name: str, template: dict, out: list[Finding]) -> None:
    metrics = _metrics_of(template)
    guard = [m for m in metrics if m.get("name") == MIN_TRAFFIC_METRIC]
    if not any(_text(m.get("inconclusiveCondition")) for m in guard):
        out.append(
            (
                "minimum traffic",
                f"{name}: no {MIN_TRAFFIC_METRIC} metric with an inconclusiveCondition",
            )
        )
    pinned = ANALYSIS_TEMPLATES[name]
    reads = any(
        pinned in json.dumps(m.get("provider"), default=str)
        for m in metrics
        if m.get("name") != MIN_TRAFFIC_METRIC
    )
    if not reads:
        out.append(("analysis template", f"{name}: no metric reads {pinned}"))


def _check_analysis(canary: dict, where: str, index: Index, out: list[Finding]) -> None:
    listed = _dig(canary, "analysis", "templates")
    listed = listed if isinstance(listed, list) else []
    referenced = {item.get("templateName") for item in listed if isinstance(item, dict)}
    for name in ANALYSIS_TEMPLATES:
        template = index.get(("AnalysisTemplate", name))
        if template is None:
            out.append(
                ("analysis template", f"{name}: no AnalysisTemplate of that name")
            )
        else:
            _check_template(name, template, out)
        if name not in referenced:
            out.append(("analysis template", f"{where}: does not reference {name}"))


OTHER_WORKLOADS = frozenset(("Deployment", "StatefulSet", "DaemonSet"))


def lint_rollout(rollout: dict, index: Index, out: list[Finding]) -> None:
    """Append the findings of one Rollout and its companion resources to ``out``."""
    where = str(_dig(rollout, "metadata", "name"))
    _check_identity(rollout, where, out)
    canary = _check_strategy(rollout, where, out)
    _check_pod(rollout, where, out)
    _check_companions(_service_of(rollout), index, out)
    _check_analysis(canary, where, index, out)


def lint_manifests(directory: str | Path) -> list[Finding]:
    """Return the zero-downtime findings of the manifests under ``directory``."""
    resources = load_manifests(directory)
    index = _index(resources)
    out: list[Finding] = []
    rollouts = [item for item in resources if item["kind"] == "Rollout"]
    if not rollouts:
        return [("rollout", "no Rollout in the rendered manifests")]
    for rollout in rollouts:
        lint_rollout(rollout, index, out)
    for item in resources:
        if item["kind"] in OTHER_WORKLOADS:
            name = _dig(item, "metadata", "name")
            out.append(("workload", f"{item['kind']} {name}: use an Argo Rollout"))
    for service in (item for item in resources if item["kind"] == "Service"):
        _check_labels(service, f"Service {_dig(service, 'metadata', 'name')}", out)
    return out


def _cmd_lint_manifests(args: argparse.Namespace) -> int:
    try:
        findings = lint_manifests(args.directory)
    except UnsupportedInput as error:
        print(f"{NOT_RUN}: {error}")
        return 1
    except OSError as error:
        print(f"ERROR: cannot read {args.directory}: {error}", file=sys.stderr)
        return 2
    for rule, detail in findings:
        print(f"VIOLATION: {rule}: {detail}")
    if findings:
        return 1
    print("OK")
    return 0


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
    lint.add_argument("directory", help="directory of rendered YAML manifests")
    lint.set_defaults(func=_cmd_lint_manifests)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
