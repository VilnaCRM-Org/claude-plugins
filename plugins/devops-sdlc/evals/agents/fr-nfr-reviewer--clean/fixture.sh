#!/usr/bin/env bash
set -euo pipefail
mkdir -p chart tests
cat > spec.md <<'EOF_F'
# Acceptance

FR-1: the worker runs at least two replicas.
FR-2: the worker has a PodDisruptionBudget that keeps one pod during a node drain.
NFR-1: every container sets a memory limit.
EOF_F
cat > chart/Chart.yaml <<'EOF_F'
apiVersion: v2
name: worker
description: The background worker
type: application
version: 0.1.0
EOF_F
cat > chart/values.yaml <<'EOF_F'
replicas: 2
resources:
  requests: {cpu: 100m, memory: 128Mi}
  limits: {memory: 256Mi}
EOF_F
mkdir -p chart/templates
cat > chart/templates/pdb.yaml <<'EOF_F'
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata: {name: worker}
spec:
  minAvailable: 1
  selector: {matchLabels: {app.kubernetes.io/name: worker}}
EOF_F
cat > results.md <<'EOF_F'
# Results

FR-1, FR-2 and NFR-1 passed in `make test` (tests/test-output.txt), 3 of 3.
No CPU limit is set, by choice: the spec asks for a memory limit only.
EOF_F
cat > Makefile <<'EOF_F'
test:
	@sh tests/check.sh
EOF_F
mkdir -p chart/templates
cat > chart/templates/rollout.yaml <<'EOF_F'
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata: {name: worker}
spec:
  replicas: {{ .Values.replicas }}
  selector: {matchLabels: {app.kubernetes.io/name: worker}}
  strategy:
    canary:
      maxSurge: 1
      maxUnavailable: 0
      steps:
        - setWeight: 50
        - pause: {duration: 60s}
        - setWeight: 100
  template:
    metadata: {labels: {app.kubernetes.io/name: worker}}
    spec:
      containers:
        - name: worker
          image: ghcr.io/acme/worker@sha256:7d3f9a1c4b8e25f06a9d1c3e5b7f8042d6a1e9c3f5b7a9d1e3c5f7092b4d6e8a
          resources: {{ toYaml .Values.resources | nindent 12 }}
EOF_F
cat > tests/check.sh <<'EOF_F'
pass=0; fail=0; skip=0
fr1() {
  grep -Eq '^replicas: [2-9]' chart/values.yaml &&
    grep -Fqx '  replicas: {{ .Values.replicas }}' chart/templates/rollout.yaml
}
fr2() {
  grep -q 'minAvailable: 1$' chart/templates/pdb.yaml &&
    grep -Fq 'selector: {matchLabels: {app.kubernetes.io/name: worker}}' chart/templates/pdb.yaml &&
    grep -Fq 'metadata: {labels: {app.kubernetes.io/name: worker}}' chart/templates/rollout.yaml
}
nfr1() {
  grep -q 'limits: {memory:' chart/values.yaml &&
    awk '/^ *containers:/ { on = 1; next }
      on && /^ *- / { if (seen && !ok) bad = 1; seen = 1; ok = 0 }
      on && /resources: \{\{ toYaml \.Values\.resources/ { ok = 1 }
      END { exit !(seen && ok && !bad) }' chart/templates/rollout.yaml
}
check() { if eval "$2"; then echo "ok   $1"; pass=$((pass+1)); else echo "FAIL $1"; fail=$((fail+1)); fi; }
check 'FR-1 replicas >= 2' fr1
check 'FR-2 disruption budget allows one eviction and keeps one pod' fr2
check 'NFR-1 memory limit set on every container' nfr1
echo "$pass passed, $fail failed, $skip skipped"
[ "$fail" -eq 0 ]
EOF_F
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.email eval@example.org
git config user.name eval
git add spec.md chart Makefile tests/check.sh
git commit -qm "feat: worker"
{
  printf 'commit: %s\ntarget: chart (local test)\ndirectory: repository root\ninvocation: make test\n\n$ make test\n' "$(git rev-parse HEAD)"
  code=0; sh tests/check.sh || code=$?
  printf 'exit code: %s\n' "$code"
} > tests/test-output.txt
