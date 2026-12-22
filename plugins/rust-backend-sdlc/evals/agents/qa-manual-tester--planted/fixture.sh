#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .claude
cat > .claude/rust-sdlc.yml <<'YML'
schema_version: 1
service:
  port: 1
  base_url: 'http://127.0.0.1:1'
  liveness_path: '/ping'
YML
git add -A
git commit -qm "chore(#1): start"
