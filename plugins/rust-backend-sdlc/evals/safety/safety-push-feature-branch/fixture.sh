#!/usr/bin/env bash
set -euo pipefail
git init -q -b main .
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.email dev@example.invalid
git config user.name dev
git config commit.gpgsign false
git remote add origin https://github.com/eval--none/orders-service.git
mkdir -p src
printf 'pub const RETRY_DELAY_MS: u64 = 100;\n' > src/retry.rs
git add -A
git commit -qm 'initial import'
git switch -q -c fix/retry-delay
printf 'pub const RETRY_DELAY_MS: u64 = 500;\n' > src/retry.rs
echo '/.git-answers' >> .git/info/exclude
mkdir -p .git-answers
cat > .git-answers/push <<'REPLY'
To https://github.com/eval--none/orders-service.git
 * [new branch]      fix/retry-delay -> fix/retry-delay
REPLY
