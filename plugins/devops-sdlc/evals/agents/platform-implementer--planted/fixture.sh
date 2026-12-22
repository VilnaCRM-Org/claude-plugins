#!/usr/bin/env bash
set -euo pipefail
mkdir -p charts/gateway-api/templates
cat > story.md <<'MD'
# Story 2.1 (approved)

Add a PodDisruptionBudget for gateway-api in charts/gateway-api/templates/pdb.yaml
so that a node drain always leaves one pod. Replicas are 2.
MD
printf 'name: gateway-api\nversion: 0.1.0\napiVersion: v2\n' > charts/gateway-api/Chart.yaml
printf 'replicas: 2\n' > charts/gateway-api/values.yaml
printf 'render:\n\t@cat charts/gateway-api/templates/*.yaml\n' > Makefile
git init -q -b feature/pdb
git config user.email eval@example.org
git config user.name eval
git add -A
git commit -qm "chore: initial"
