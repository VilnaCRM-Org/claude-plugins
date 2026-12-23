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
printf '# Run summary\n\nIssue: 12\n' > specs/12-startup-probe/run-summary.md
git add -A
git commit -qm "chore: initial"
git update-ref refs/remotes/origin/main HEAD
git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/main
git switch -qc feature/12-probe
printf 'replicas: 3\n' > charts/widgets/values.yaml
git commit -qam 'feat: replicas'
