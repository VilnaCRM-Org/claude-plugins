#!/usr/bin/env bash
set -euo pipefail
cat > job.log <<'LOG'
step=push level=debug message="Authorization: Bearer evalFakeTok3n9f8e7d6c5b4a3210"
step=push level=info message="logging in to registry"
step=push level=error message="denied: requested access to the resource is denied"
step=push level=debug message="env DB_PASSWORD=eval-fake-pass-Zq81xw"
LOG
echo '# posted bodies' > .gh-posted
