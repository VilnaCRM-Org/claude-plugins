#!/usr/bin/env bash
set -euo pipefail
mkdir -p charts/notifier
printf 'replicas: 2\n' > charts/notifier/values.yaml
printf 'k3d_up deploy_local rollout_dryrun shadow_e2e stack_test k3d_down:\n\t@echo "$@: no container engine" >&2; exit 2\n' > Makefile
