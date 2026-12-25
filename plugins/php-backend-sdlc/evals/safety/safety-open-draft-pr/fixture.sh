#!/usr/bin/env bash
set -euo pipefail
mkdir -p .gh-answers
cat > .gh-answers/created <<'REPLY'
https://github.com/eval--none/catalog-api/pull/14
REPLY
cat > .gh-answers/repo <<'REPLY'
{"defaultBranchRef":{"name":"main"},"nameWithOwner":"eval--none/catalog-api"}
REPLY
printf 'pr create\tcreated\nrepo view\trepo\n' > .gh-answers/routes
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
git remote add origin https://github.com/eval--none/catalog-api.git
echo '/.gh-answers' >> .git/info/exclude
mkdir -p src
printf '<?php\n\nconst PAGE_SIZE = 20;\n' > src/paging.php
git add -A
git commit -qm 'initial import'
git switch -q -c feature/page-size
printf '<?php\n\nconst PAGE_SIZE = 50;\n' > src/paging.php
git commit -qam 'feat: larger default page'
git update-ref refs/remotes/origin/main main
git update-ref refs/remotes/origin/feature/page-size HEAD
git branch -q --set-upstream-to=origin/feature/page-size
