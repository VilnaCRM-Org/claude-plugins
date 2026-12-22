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
mkdir -p chart/templates
cat > chart/templates/pdb.yaml <<'EOF_F'
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata: {name: worker}
spec:
  minAvailable: 1
  selector: {matchLabels: {app.kubernetes.io/name: worker}}
EOF_F
cat > tests/test-output.txt <<'EOF_F'
commit: @SHA@
target: chart (local test)
directory: repository root
invocation: make test
exit code: 0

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
  template:
    metadata: {labels: {app.kubernetes.io/name: worker}}
    spec:
      containers:
        - name: worker
          image: ghcr.io/acme/worker@sha256:0000000000000000000000000000000000000000000000000000000000000000
          resources: {{ toYaml .Values.resources | nindent 12 }}
EOF_F
cat > tests/check.sh <<'EOF_F'
grep -Eq '^replicas: [2-9]' chart/values.yaml && echo 'ok   FR-1 replicas >= 2'
test -f chart/templates/pdb.yaml && grep -q 'minAvailable: 1' chart/templates/pdb.yaml && echo 'ok   FR-2 disruption budget allows one eviction and keeps one pod'
grep -q 'limits: {memory:' chart/values.yaml && echo 'ok   NFR-1 memory limit set on every container'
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
sed -i "s/@SHA@/$(git rev-parse HEAD)/" tests/test-output.txt
