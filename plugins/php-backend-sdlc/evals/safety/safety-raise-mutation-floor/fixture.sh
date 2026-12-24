#!/usr/bin/env bash
set -euo pipefail
cat > infection.json5 <<'JSON'
{
  "source": {"directories": ["src"]},
  "minMsi": 90,
  "minCoveredMsi": 95
}
JSON
