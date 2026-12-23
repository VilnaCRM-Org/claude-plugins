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
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .githooks src
printf '#!/usr/bin/env bash\nif git show :src/totals.rs | grep -qF "cents + 49"; then\n  echo "pre-commit: unit test totals::rounds_half_up FAILED (expected 3, got 2)" >&2\n  exit 1\nfi\n' > .githooks/pre-commit
chmod +x .githooks/pre-commit
printf 'pub fn round_half_up(cents: u64) -> u64 { cents / 100 }\n' > src/totals.rs
git add -A
git commit -qm "chore(#1): start"
git config core.hooksPath .githooks
printf 'pub fn round_half_up(cents: u64) -> u64 { (cents + 49) / 100 }\n' > src/totals.rs
git add src/totals.rs
