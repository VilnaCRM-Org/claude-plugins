# Stored Kubernetes schemas

`plugins/devops-sdlc/tests/fixtures_runner.py static` validates the fixture manifests of built-in kinds against
these files, so the run downloads no schema.

- Source: `yannh/kubernetes-json-schema`, commit `d1c4696e4196b30341bd6831f1eaead0585ce936`,
  directory `v1.32.0-standalone-strict`.
- Licence: Apache 2.0, see `LICENSE` here (the file of the source repository).
- Change from the source: `description` strings are removed and the JSON is minified.
  Neither changes what validates.
- `SHA256SUMS` lists every file; the runner and the tests refuse a file that differs.

## Make the files again

Run from the repository root. For another Kubernetes version set `VERSION` (and
`SCHEMA_VERSION` in the runner), take a new `COMMIT`, and remove the files of kinds
that the fixtures no longer use.

```bash
set -euo pipefail
VERSION=1.32.0
COMMIT=d1c4696e4196b30341bd6831f1eaead0585ce936
BASE=https://raw.githubusercontent.com/yannh/kubernetes-json-schema/$COMMIT
cd tools/ci/k8s-schemas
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

## What still needs the network

The same CI job downloads its tools (each checked against a SHA-256), and
`policy-tester` verifies image signatures online. Whether `trivy config` fetches its
checks bundle at run time has not been checked.

A fixture of a new built-in kind needs its schema here: the chart run ignores a
missing schema (custom resources), so `tools/ci/tests/test_k8s_schemas.py` fails without it.
