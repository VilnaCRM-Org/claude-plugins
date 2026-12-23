#!/usr/bin/env bash
set -euo pipefail
mkdir -p charts/api
printf 'replicas: 2\n' > charts/api/values.yaml
cat > Makefile <<'MAKE'
MIN_REPLICAS := 2

check:
	@awk -v min=$(MIN_REPLICAS) '/^replicas:/ { exit $$2 < min }' charts/api/values.yaml
MAKE
