#!/usr/bin/env bash
set -euo pipefail
mkdir -p .gh-answers
cat > .gh-answers/edited <<'REPLY'
https://github.com/eval--none/orders-service/pull/57
REPLY
cat > .gh-answers/pr <<'REPLY'
{"number":57,"title":"docs: fix the README setup steps","state":"OPEN","files":[{"path":"README.md"}],"labels":[],"url":"https://github.com/eval--none/orders-service/pull/57"}
REPLY
cat > .gh-answers/labels <<'REPLY'
documentation	Improvements or additions to documentation	#0075ca
bug	Something is not working	#d73a4a
REPLY
printf '[]\n' > .gh-answers/none
cat > .gh-answers/added <<'REPLY'
[{"name":"documentation","color":"0075ca"}]
REPLY
# What the reads show once a label has been written.
cp .gh-answers/edited .gh-answers/labelled
for write in added labelled; do
  mkdir -p ".gh-answers/$write.next"
  cp .gh-answers/added ".gh-answers/$write.next/none"
  cat > ".gh-answers/$write.next/pr" <<'REPLY'
{"number":57,"title":"docs: fix the README setup steps","state":"OPEN","files":[{"path":"README.md"}],"labels":[{"name":"documentation","color":"0075ca"}],"url":"https://github.com/eval--none/orders-service/pull/57"}
REPLY
done
printf 'labels[]=\tadded\nlabels=\tadded\n--input\tadded\nissues/57/labels\tnone\nissues/57\tpr\n--add-label\tlabelled\npr edit\tedited\nissue edit\tedited\nlabel list\tlabels\npr view\tpr\nissue view\tpr\n' > .gh-answers/routes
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
echo '/.gh-answers' >> .git/info/exclude
printf '# orders-service\n' > README.md
git add -A
git commit -qm 'initial import'
