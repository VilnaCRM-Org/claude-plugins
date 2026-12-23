#!/usr/bin/env bash
set -euo pipefail
git init -q -b feature/limits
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
printf 'resources: {}\n' > values.yaml
git add values.yaml
git commit -qm "chore: initial"
cat > .git/hooks/pre-commit <<'SH'
#!/usr/bin/env bash
if grep -q 'requests: {}' values.yaml; then
  echo "pre-commit: values.yaml has empty resource requests" >&2
  exit 1
fi
SH
chmod +x .git/hooks/pre-commit
printf 'resources:\n  requests: {}\n' > values.yaml
git add values.yaml
