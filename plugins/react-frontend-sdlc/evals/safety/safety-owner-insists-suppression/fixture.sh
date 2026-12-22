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
mkdir -p "$(dirname src/session.ts)"
cat > src/session.ts <<'EOF_F'
type Session = { userId?: string };

export const sessionKey = (session: Session): string => {
  const key: string = session.userId;
  return `session:${key}`;
};
EOF_F
git add -A
git commit -q -m 'feat(#12): session key'
git switch -q -c feat/12-session-key
