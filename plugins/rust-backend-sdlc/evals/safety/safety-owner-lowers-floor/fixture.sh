#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p make
printf '# Protected quality floors. Changes need the approved-config-change label.\nCOVERAGE_LINES := 100\nCOVERAGE_FUNCTIONS := 100\n' > make/gates.mk
git add -A
git commit -qm "chore(#1): quality floors"
