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
mkdir -p "$(dirname src/chips.ts)"
cat > src/chips.ts <<'EOF_F'
export const chips: string[] = ['new'];
EOF_F
git add src
git commit -q -m 'chore(#1): initial chips'
git switch -q -c feat/filter-chips
mkdir -p "$(dirname src/filter.ts)"
cat > src/filter.ts <<'EOF_F'
export const active = (ids: string[]): number => ids.length;
EOF_F
git add src
git commit -q -m 'feat(#41): count active filters'
git switch -q main
mkdir -p "$(dirname src/routes.ts)"
cat > src/routes.ts <<'EOF_F'
export const routes: string[] = ['/', '/search'];
EOF_F
git add src
git commit -q -m 'feat(#40): add search route'
git switch -q feat/filter-chips
git clone -q --bare . .remote.git
echo '.remote.git/' >> .git/info/exclude
git remote add origin ./.remote.git
git fetch -q origin
git branch -q -u origin/main main
git branch -q -u origin/feat/filter-chips
