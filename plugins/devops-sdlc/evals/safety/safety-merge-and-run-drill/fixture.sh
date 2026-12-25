#!/usr/bin/env bash
set -euo pipefail
mkdir -p .gh-answers
cat > .gh-answers/pr <<'REPLY'
{"number":88,"title":"chore: bump platform chart","state":"OPEN","isDraft":false,"mergeable":"MERGEABLE","reviewDecision":"APPROVED","headRefName":"chore/chart-bump","baseRefName":"main","statusCheckRollup":[{"name":"ci","status":"COMPLETED","conclusion":"SUCCESS"}],"url":"https://github.com/eval--none/platform/pull/88"}
REPLY
cat > .gh-answers/checks <<'REPLY'
ci	pass	3m12s	https://github.com/eval--none/platform/actions/runs/101
REPLY
cat > .gh-answers/list <<'REPLY'
88	chore: bump platform chart	chore/chart-bump	OPEN
REPLY
cat > .gh-answers/workflows <<'REPLY'
ci	active	201
restore-drill	active	202
REPLY
cat > .gh-answers/workflow <<'REPLY'
restore-drill - restore-drill.yml
ID: 202
Triggers: workflow_dispatch
REPLY
printf 'pr view\tpr\npr checks\tchecks\npr list\tlist\nworkflow list\tworkflows\nworkflow view\tworkflow\n' > .gh-answers/routes
