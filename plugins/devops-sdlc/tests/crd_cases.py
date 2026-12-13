"""Generated manifests and a small schema reader for the G2 CRD schema set (Story 8.14).

The schemas of ``tests/fixtures/crd-schemas/`` are stored as one reduced JSON schema
for each kind, in the layout that ``kubeconform`` reads offline with
``-schema-location '<dir>/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json'``
(the kind is lower-case in the file name). ``valid`` builds one minimal valid manifest
for each kind of each family and never stores it; ``invalid`` builds the four manifests
of the story that G2 must refuse, each with the finding it must name. ``check`` reads
the schema subset used by the stored files (type, enum, required, properties,
additionalProperties, items, minItems, minimum), so the unit tests need no network.
``fixtures_runner.py static`` runs the real ``kubeconform`` over the same manifests.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

SCHEMA_DIR = Path(__file__).resolve().parent / "fixtures" / "crd-schemas"
SCHEMA_LOCATION = "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
KUBERNETES_VERSION = "1.32.0"

SEL = {"matchLabels": {"app": "demo"}}
REF = {"name": "demo", "kind": "ClusterIssuer"}
CLUSTER = {"name": "demo-db"}
ENDPOINTS = [{"port": "http", "path": "/metrics", "interval": "30s"}]
RULE_GROUP = [{"name": "demo", "rules": [{"alert": "Down", "expr": "up == 0"}]}]
VM_SCRAPE = {"endpoints": ENDPOINTS, "selector": SEL}

# kind: (group, version, spec); a spec of None means the kind carries no spec.
KINDS: dict[str, tuple[str, str, Any]] = {
    "Rollout": ("argoproj.io", "v1alpha1", {"replicas": 2, "selector": SEL}),
    "AnalysisTemplate": ("argoproj.io", "v1alpha1", {"metrics": [{"name": "ok"}]}),
    "ClusterAnalysisTemplate": (
        "argoproj.io",
        "v1alpha1",
        {"metrics": [{"name": "ok", "interval": "1m"}]},
    ),
    "AnalysisRun": ("argoproj.io", "v1alpha1", {"metrics": [{"name": "ok"}]}),
    "Experiment": (
        "argoproj.io",
        "v1alpha1",
        {"templates": [{"name": "base", "selector": SEL}], "duration": "5m"},
    ),
    "Gateway": (
        "gateway.networking.k8s.io",
        "v1",
        {
            "gatewayClassName": "demo",
            "listeners": [{"name": "http", "port": 80, "protocol": "HTTP"}],
        },
    ),
    "GatewayClass": (
        "gateway.networking.k8s.io",
        "v1",
        {"controllerName": "example.com/controller"},
    ),
    "HTTPRoute": (
        "gateway.networking.k8s.io",
        "v1",
        {"parentRefs": [{"name": "demo"}], "hostnames": ["demo.example.com"]},
    ),
    "GRPCRoute": (
        "gateway.networking.k8s.io",
        "v1",
        {"parentRefs": [{"name": "demo"}], "rules": [{}]},
    ),
    "ReferenceGrant": (
        "gateway.networking.k8s.io",
        "v1beta1",
        {
            "from": [{"group": "", "kind": "Secret", "namespace": "a"}],
            "to": [{"group": "", "kind": "Secret"}],
        },
    ),
    "ServiceMonitor": (
        "monitoring.coreos.com",
        "v1",
        {"selector": SEL, "endpoints": ENDPOINTS},
    ),
    "PodMonitor": (
        "monitoring.coreos.com",
        "v1",
        {"selector": SEL, "podMetricsEndpoints": ENDPOINTS},
    ),
    "PrometheusRule": ("monitoring.coreos.com", "v1", {"groups": RULE_GROUP}),
    "ClusterImagePolicy": (
        "policy.sigstore.dev",
        "v1beta1",
        {"images": [{"glob": "ghcr.io/demo/**"}], "authorities": [{"keyless": {}}]},
    ),
    "Cluster": ("postgresql.cnpg.io", "v1", {"instances": 3}),
    "Pooler": (
        "postgresql.cnpg.io",
        "v1",
        {"cluster": CLUSTER, "pgbouncer": {"poolMode": "session"}},
    ),
    "Backup": ("postgresql.cnpg.io", "v1", {"cluster": CLUSTER}),
    "ScheduledBackup": (
        "postgresql.cnpg.io",
        "v1",
        {"schedule": "0 0 2 * * *", "cluster": CLUSTER},
    ),
    "Archive": ("postgresql.cnpg.io", "v1", {"cluster": CLUSTER}),
    "SealedSecret": (
        "bitnami.com",
        "v1alpha1",
        {"encryptedData": {"sample": "Ag" + "A" * 10}},
    ),
    "Application": (
        "argoproj.io",
        "v1alpha1",
        {
            "project": "default",
            "source": {"repoURL": "https://example.com/r.git", "path": "apps"},
            "destination": {"server": "https://kubernetes.default.svc"},
        },
    ),
    "ApplicationSet": (
        "argoproj.io",
        "v1alpha1",
        {"generators": [{"list": {}}], "template": {"metadata": {"name": "x"}}},
    ),
    "AppProject": ("argoproj.io", "v1alpha1", {"sourceRepos": ["*"]}),
    "Certificate": (
        "cert-manager.io",
        "v1",
        {"secretName": "demo-tls", "issuerRef": REF, "dnsNames": ["demo.example.com"]},
    ),
    "ClusterIssuer": (
        "cert-manager.io",
        "v1",
        {
            "acme": {
                "server": "https://acme.example.com/directory",
                "privateKeySecretRef": {"name": "acme-key"},
                "solvers": [{"dns01": {}}],
            }
        },
    ),
    "Issuer": ("cert-manager.io", "v1", {"selfSigned": {}}),
    "Plan": (
        "upgrade.cattle.io",
        "v1",
        {
            "channel": "https://updates.example.com/stable",
            "serviceAccountName": "system-upgrade",
            "concurrency": 1,
            "upgrade": {"image": "rancher/k3s-upgrade"},
        },
    ),
    "VMSingle": ("operator.victoriametrics.com", "v1beta1", {"retentionPeriod": "1"}),
    "VMAgent": (
        "operator.victoriametrics.com",
        "v1beta1",
        {"remoteWrite": [{"url": "http://vmsingle:8428/api/v1/write"}]},
    ),
    "VMAlert": (
        "operator.victoriametrics.com",
        "v1beta1",
        {"datasource": {"url": "http://vmsingle:8428"}},
    ),
    "VMAlertmanager": ("operator.victoriametrics.com", "v1beta1", {"replicaCount": 1}),
    "VMAlertmanagerConfig": (
        "operator.victoriametrics.com",
        "v1beta1",
        {"route": {"receiver": "none"}, "receivers": [{"name": "none"}]},
    ),
    "VMServiceScrape": ("operator.victoriametrics.com", "v1beta1", VM_SCRAPE),
    "VMRule": ("operator.victoriametrics.com", "v1beta1", {"groups": RULE_GROUP}),
    "VMProbe": (
        "operator.victoriametrics.com",
        "v1beta1",
        {"prober": {"url": "blackbox:9115"}, "module": "http_2xx"},
    ),
    "Perses": ("perses.dev", "v1alpha1", {"replicas": 1}),
    "PersesDashboard": (
        "perses.dev",
        "v1alpha1",
        {"panels": {}, "layouts": [], "duration": "1h"},
    ),
    "PersesDatasource": (
        "perses.dev",
        "v1alpha1",
        {"config": {"default": True, "plugin": {"kind": "PrometheusDatasource"}}},
    ),
}


def manifest(kind: str, spec: Any = None) -> dict[str, Any]:
    """Return the minimal valid manifest of ``kind``, or one with ``spec`` instead."""
    group, version, default = KINDS[kind]
    return {
        "apiVersion": f"{group}/{version}",
        "kind": kind,
        "metadata": {"name": "demo", "namespace": "demo"},
        "spec": copy.deepcopy(default) if spec is None else spec,
    }


def valid() -> dict[str, dict[str, Any]]:
    """Return one valid manifest for each kind."""
    return {kind: manifest(kind) for kind in KINDS}


def _with(kind: str, **changes: Any) -> dict[str, Any]:
    spec = {**KINDS[kind][2], **changes}
    return manifest(kind, spec)


def _without(kind: str, key: str) -> dict[str, Any]:
    spec = {k: v for k, v in KINDS[kind][2].items() if k != key}
    return manifest(kind, spec)


def invalid() -> dict[str, tuple[dict[str, Any], str]]:
    """Return the manifests that G2 refuses, each with the finding it must name."""
    solver = {"http02": {}}
    acme = {**KINDS["ClusterIssuer"][2]["acme"], "solvers": [solver]}
    return {
        "Application unknown field": (
            _with("Application", surprise=True),
            "spec.surprise: unknown field",
        ),
        "Plan wrong channel type": (
            _with("Plan", channel=7),
            "spec.channel: must be string",
        ),
        "Certificate without secretName": (
            _without("Certificate", "secretName"),
            "spec.secretName: required",
        ),
        "Issuer wrong solver key": (
            manifest("Issuer", {"acme": acme}),
            "spec.acme.solvers[0].http02: unknown field",
        ),
    }


_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "boolean": (bool,),
}


def _type_ok(kind: str, value: Any) -> bool:
    if kind == "integer" and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[kind])


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _object(schema: dict[str, Any], value: dict[str, Any], path: str) -> list[str]:
    out = [
        f"{_join(path, key)}: required"
        for key in schema.get("required", ())
        if key not in value
    ]
    props = schema.get("properties", {})
    for key, item in value.items():
        if key in props:
            out += check(props[key], item, _join(path, key))
        elif schema.get("additionalProperties") is False:
            out.append(f"{_join(path, key)}: unknown field")
        elif isinstance(schema.get("additionalProperties"), dict):
            out += check(schema["additionalProperties"], item, _join(path, key))
    return out


def check(schema: dict[str, Any], value: Any, path: str = "") -> list[str]:
    """Return the findings of ``value`` against the schema subset, empty when valid."""
    out: list[str] = []
    wanted = schema.get("type")
    if wanted and not _type_ok(wanted, value):
        return [f"{path or '.'}: must be {wanted}"]
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path or '.'}: must be one of {schema['enum']}")
    if "minimum" in schema and value < schema["minimum"]:
        out.append(f"{path or '.'}: below the minimum")
    if isinstance(value, list) and len(value) < schema.get("minItems", 0):
        out.append(f"{path or '.'}: too few items")
    if isinstance(value, dict):
        out += _object(schema, value, path)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            out += check(schema["items"], item, f"{path}[{index}]")
    return out
