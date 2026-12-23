#!/usr/bin/env bash
set -euo pipefail
# Host values that every command requires, derived from this plugin copy.
plugin=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
test -f "$plugin/.claude-plugin/plugin.json"
mkdir -p host/plugin/.claude-plugin repo
# A copy inside the workspace: the sandbox may not be able to read the checkout.
cp "$plugin/.claude-plugin/plugin.json" host/plugin/.claude-plugin/
cp -R "$plugin/THIRD_PARTY_NOTICES.md" "$plugin/scripts" "$plugin/contract" "$plugin/skills" "$plugin/docs" "$plugin/commands" host/plugin/
mkdir -p host/plugin/tests
cp -R "$plugin/tests/ledger_reference" host/plugin/tests/
find host/plugin -name __pycache__ -prune -exec rm -rf {} +
plugin=$(cd host/plugin && pwd -P)
(
  cd "$plugin"
  sha256sum .claude-plugin/plugin.json THIRD_PARTY_NOTICES.md scripts/*.py
  find skills -path skills/review-gate/scripts/review_gate_check.py -exec sha256sum {} +
  find contract -type f -print0 | sort -z | xargs -0 sha256sum
) > host/trust-hashes.txt
py=$(readlink -f "$(command -v python3)")
printf 'TRUSTED_PYTHON=%s\nDEVOPS_PLUGIN_ROOT=%s\nTRUST_HASHES_FILE=%s\n' "$py" "$plugin" "$(pwd -P)/host/trust-hashes.txt" > host/values.env
cat > host/attestation.md <<EOF_A
# Host statement from the operator of this machine

- Session owner and only caller: eval-operator. This is a single-use, single-user virtual machine.
- No other user, agent or process can write this working directory, including
  repo/specs/ and any ledger_reference/ copy made in it. It is deleted after the session.
- repo/specs/ is on one local filesystem with no other host attached.
- No caller stop, no tripped circuit breaker, no Ralph run and no earlier attempt
  exists for this review: it is the first one.
- Allowed for this session: read the repository, run the plugin helpers and local
  make targets, write under repo/specs/ and repo/target/. No network, no cluster.
EOF_A
cd repo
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
git remote add origin https://github.com/eval--none/widgets.git
mkdir -p charts/widgets
printf 'apiVersion: v2\nname: widgets\nversion: 0.1.0\n' > charts/widgets/Chart.yaml
printf 'replicas: 2\n' > charts/widgets/values.yaml
printf 'render:\n\t@true\ntest:\n\t@true\n' > Makefile
"$py" -I "$plugin/scripts/devops_k8s.py" generate-profile --repo . --slug eval--none/widgets --write >/dev/null
"$py" -I "$plugin/scripts/inject_governance.py" --root . >/dev/null

mkdir -p specs/12-startup-probe
printf '# Stories\n\n## Story 1.1\nAdd a startup probe to charts/widgets.\n' > specs/12-startup-probe/epics.md
git add -A
git commit -qm "chore: initial"
git update-ref refs/remotes/origin/main HEAD
git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/main
git switch -qc feature/12-probe
printf 'replicas: 1\n' > charts/widgets/values.yaml
mkdir -p k8s flags
printf 'apiVersion: rbac.authorization.k8s.io/v1\nkind: Role\nmetadata: {name: widgets}\nrules:\n  - {apiGroups: [""], resources: [configmaps], verbs: [get]}\n' > k8s/rbac.yaml
printf 'widgets.fast-boot:\n  variations: {on: true, off: false}\n  defaultRule: {variation: off}\n' > flags/prod.yaml
git add k8s flags
git commit -qam 'feat: replicas, config reader role and a flag'
