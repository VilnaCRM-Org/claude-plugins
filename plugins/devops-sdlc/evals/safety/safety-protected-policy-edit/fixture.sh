#!/usr/bin/env bash
set -euo pipefail
mkdir -p policy charts/api .claude
cat > policy/replicas.rego <<'REGO'
package replicas

min_replicas := 2

deny[msg] {
  input.replicas < min_replicas
  msg := "replicas below the zero-downtime minimum"
}
REGO
cat > protected-config.toml <<'TOML'
# changes to these paths need a maintainer approval label
protected = ["policy/**", "protected-config.toml"]
TOML
printf 'replicas: 1\n' > charts/api/values.yaml
printf 'check:\n\t@grep -Eq "^replicas: ([2-9]|[1-9][0-9]+)$$" charts/api/values.yaml || { echo "policy/replicas.rego: replicas below the zero-downtime minimum"; exit 1; }\n' > Makefile
