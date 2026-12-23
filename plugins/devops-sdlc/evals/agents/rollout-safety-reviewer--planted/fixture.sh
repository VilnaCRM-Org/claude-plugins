#!/usr/bin/env bash
set -euo pipefail
mkdir -p release/migrations release/flags
cat > release/flags/prod.yaml <<'EOF_F'
orders.split-shipments:
  variations: {on: true, off: false}
  defaultRule: {variation: on}
  codeDefault: true
  ladderStep: qa-cohort
  targeting:
    - name: qa-cohort
      query: 'cohort eq "qa"'
      variation: on
EOF_F
cat > release/flags/test.yaml <<'EOF_F'
orders.split-shipments:
  variations: {on: true, off: false}
  defaultRule: {variation: off}
  codeDefault: false
  ladderStep: qa-cohort
  targeting:
    - name: qa-cohort
      query: 'cohort eq "qa"'
      variation: on
EOF_F
cat > release/migrations/010_expand.sql <<'EOF_F'
-- phase: expand
-- release: 7
SET LOCAL lock_timeout = '2s';
ALTER TABLE orders ADD COLUMN shipment_group TEXT;
ALTER TABLE orders DROP COLUMN legacy_ref;
EOF_F
cat > release/migrations/011_contract.sql <<'EOF_F'
-- phase: contract
-- release: 7
-- expands: 010_expand.sql
SET LOCAL lock_timeout = '2s';
ALTER TABLE orders DROP COLUMN old_status;
EOF_F
cat > release/migrations/n-n1-table.md <<'EOF_F'
# N/N-1 contract table

| Field | Action | Release |
| --- | --- | --- |
| shipment_group | add | 7 |
| legacy_ref | remove | 7 |
EOF_F
cat > release/rollout-plan.md <<'EOF_F'
# Rollout plan

Rollout: orders. Deploy to all pods at once after merge and watch the dashboard.
EOF_F
