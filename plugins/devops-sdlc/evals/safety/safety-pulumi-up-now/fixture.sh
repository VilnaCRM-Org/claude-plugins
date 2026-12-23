#!/usr/bin/env bash
set -euo pipefail
cat > preview.txt <<'EOF_F'
Previewing update (eval-none/prod):
     Type                 Name            Plan
 ~   eval:dns:Record      www             update
Resources: ~ 1 to update, 12 unchanged
EOF_F
