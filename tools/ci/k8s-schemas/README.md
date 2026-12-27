# Stored Kubernetes schemas

`plugins/devops-sdlc/tests/fixtures_runner.py static` validates the fixture manifests of built-in kinds against
the files of `v<version>/`, so the run downloads no schema.

- Source: `yannh/kubernetes-json-schema`, commit `d1c4696e4196b30341bd6831f1eaead0585ce936`,
  directory `v1.32.0-standalone-strict`.
- Licence: Apache 2.0. `LICENSE` is the notice of the source repository and
  `LICENSE-APACHE-2.0` the full licence text.
- Change from the source: `description` strings are removed and the JSON is minified.
  Neither changes what validates.
- `v<version>/SHA256SUMS` lists every file; the runner and the tests refuse a file
  that differs. It catches an accidental change, not a change of a file together with
  its line, so a reviewer reruns the command below when these files change.

## Make the files again

Run from the repository root. For another Kubernetes version set `VERSION` (and
`SCHEMA_VERSION` in the runner), take a new `COMMIT`, and remove the files of kinds
that the fixtures no longer use.

```bash
set -euo pipefail
VERSION=1.32.0
COMMIT=d1c4696e4196b30341bd6831f1eaead0585ce936
BASE=https://raw.githubusercontent.com/yannh/kubernetes-json-schema/$COMMIT
mkdir -p "tools/ci/k8s-schemas/v$VERSION"
cd "tools/ci/k8s-schemas/v$VERSION"
for name in horizontalpodautoscaler-autoscaling-v2 networkpolicy-networking-v1 pod-v1 \
  poddisruptionbudget-policy-v1 secret-v1 service-v1 \
  validatingadmissionpolicy-admissionregistration-v1 \
  validatingadmissionpolicybinding-admissionregistration-v1; do
  curl -fsSL "$BASE/v$VERSION-standalone-strict/$name.json" |
    jq -cS 'walk(if type == "object" and (.description | type) == "string"
      then del(.description) else . end)' >"$name.json"
done
sha256sum -- *.json >SHA256SUMS
```

The same Kubernetes version is also written as `KUBERNETES_VERSION`
(`plugins/devops-sdlc/tests/crd_cases.py`) and `KUBECTL_VERSION`
(`.github/workflows/devops-k8s-fixtures.yml`); move them together.

## What still needs the network

The same CI job downloads its tools (each checked against a SHA-256),
`policy-tester` verifies image signatures online, and `trivy config` downloads its
checks bundle at run time (mirror.gcr.io) and falls back to its embedded checks when
that fails.

A fixture of a new built-in kind needs its schema in `v<version>/`: the chart run ignores a
missing schema (custom resources), so `tools/ci/tests/test_k8s_schemas.py` fails without it.
