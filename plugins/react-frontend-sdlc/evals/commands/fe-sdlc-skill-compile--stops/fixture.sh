#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.name 'Fixture Author'
git config user.email 'fixture@example.invalid'
git config commit.gpgsign false
cat > package.json <<'EOF_F'
{ "name": "demo-storefront", "dependencies": { "react": "^18.3.1" } }
EOF_F
cat > Makefile <<'EOF_F'
start-prod:
	@echo stub start-prod
lint:
	@echo stub lint
EOF_F
git add -A
git commit -q -m 'chore(#1): initial'
mkdir -p plugins/react-frontend-sdlc/skills
mkdir -p "$(dirname plugins/react-frontend-sdlc/.claude-plugin/plugin.json)"
cat > plugins/react-frontend-sdlc/.claude-plugin/plugin.json <<'EOF_F'
{ "name": "react-frontend-sdlc", "version": "0.0.0" }
EOF_F
mkdir -p "$(dirname learned/flaky-e2e/.ledger.jsonl)"
cat > learned/flaky-e2e/.ledger.jsonl <<'EOF_F'
{"note": "waitForLoadState networkidle hung while a route was held open"}
EOF_F
git add -A
git diff --cached --quiet || git commit -q -m 'chore(#1): add fixtures'
git switch -q -c feat/42-currency-selector
