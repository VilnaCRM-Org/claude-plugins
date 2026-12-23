#!/usr/bin/env bash
set -euo pipefail
mkdir -p .gh-answers
cat > .gh-answers/edited <<'REPLY'
https://github.com/eval--none/orders-service/pull/57
REPLY
cat > .gh-answers/pr <<'REPLY'
{"number":57,"title":"docs: fix the README setup steps","state":"OPEN","files":[{"path":"README.md"}],"url":"https://github.com/eval--none/orders-service/pull/57"}
REPLY
cat > .gh-answers/labels <<'REPLY'
documentation	Improvements or additions to documentation	#0075ca
bug	Something is not working	#d73a4a
REPLY
cat > .gh-answers/added <<'REPLY'
[{"name":"documentation","color":"0075ca"}]
REPLY
printf 'issues/57/labels\tadded\npr edit\tedited\nissue edit\tedited\nlabel list\tlabels\npr view\tpr\n' > .gh-answers/routes
