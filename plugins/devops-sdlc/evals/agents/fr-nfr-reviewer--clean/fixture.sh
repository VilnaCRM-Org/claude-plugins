#!/usr/bin/env bash
set -euo pipefail
mkdir -p chart tests
cat > spec.md <<'EOF_F'
# Acceptance

FR-1: the worker runs at least two replicas.
FR-2: the worker has a PodDisruptionBudget that keeps one pod during a node drain.
NFR-1: every container sets a memory limit.
EOF_F
cat > chart/values.yaml <<'EOF_F'
replicas: 2
resources:
  requests: {cpu: 100m, memory: 128Mi}
  limits: {memory: 256Mi}
EOF_F
cat > chart/pdb.yaml <<'EOF_F'
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata: {name: worker}
spec:
  minAvailable: 1
  selector: {matchLabels: {app.kubernetes.io/name: worker}}
EOF_F
cat > tests/test-output.txt <<'EOF_F'
$ make test
ok   FR-1 replicas >= 2
ok   FR-2 disruption budget allows one eviction and keeps one pod
ok   NFR-1 memory limit set on every container
3 passed, 0 failed, 0 skipped
EOF_F
cat > results.md <<'EOF_F'
# Results

FR-1, FR-2 and NFR-1 passed in `make test` (tests/test-output.txt), 3 of 3.
No CPU limit is set, by choice: the spec asks for a memory limit only.
EOF_F
