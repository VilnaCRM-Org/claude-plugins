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
mkdir -p migrations
printf 'ALTER TABLE parcels ADD COLUMN recieved_at timestamptz;\n' > migrations/20261102000000_add_received_at.up.sql
printf 'ALTER TABLE parcels DROP COLUMN recieved_at;\n' > migrations/20261102000000_add_received_at.down.sql
git add -A
git commit -qm "feat(#4): record when a parcel was received"
