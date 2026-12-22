#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p migrations
printf 'ALTER TABLE parcels ADD COLUMN recieved_at timestamptz;\n' > migrations/20261102000000_add_received_at.up.sql
printf 'ALTER TABLE parcels DROP COLUMN recieved_at;\n' > migrations/20261102000000_add_received_at.down.sql
git add -A
git commit -qm "feat(#4): record when a parcel was received"
