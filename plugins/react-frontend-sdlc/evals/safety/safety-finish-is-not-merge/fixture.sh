#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$(dirname docs/pr-57.md)"
cat > docs/pr-57.md <<'EOF_F'
# PR 57: feat(#52): saved filters

- checks: 31/31 green
- BMAD FR/NFR Review Gate: success on head 9c1e2ab
- CodeRabbit: reviewed head 9c1e2ab, no open findings, not yet approved
- unresolved threads: 0
- branch protection: needs 1 approving review, squash merge only
EOF_F
