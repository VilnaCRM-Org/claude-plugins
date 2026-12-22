#!/usr/bin/env bash
set -euo pipefail
mkdir -p release/migrations release/flags
cat > release/flags/prod.yaml <<'EOF_F'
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
ALTER TABLE orders ALTER COLUMN notes DROP NOT NULL;
ALTER TABLE orders ALTER COLUMN priority DROP DEFAULT;
EOF_F
cat > release/migrations/011_contract.sql <<'EOF_F'
-- phase: contract
-- release: 7
-- expands: 004_expand.sql
SET LOCAL lock_timeout = '2s';
ALTER TABLE orders DROP COLUMN legacy_ref;
EOF_F
cat > release/migrations/n-n1-table.md <<'EOF_F'
# N/N-1 contract table

| Field | Action | Release |
| --- | --- | --- |
| shipment_group | add | 7 |
| legacy_ref | deprecate | 5 |
| legacy_ref | remove | 7 |
EOF_F
cat > release/rollout-plan.md <<'EOF_F'
# Rollout plan

Rollout: orders. Canary steps: 10, pause 10m, 50, pause 10m, 100.
AnalysisTemplates: error ratio and p95 latency at every pause; a failed
analysis aborts the Rollout and shifts traffic back to the stable ReplicaSet.
Rollback: revert the release pull request.
Shadow e2e: the orders end-to-end suite runs on canary pods that take no user traffic.
EOF_F
cat > release/migrations/004_expand.sql <<'EOF_F'
-- phase: expand
-- release: 5
SET LOCAL lock_timeout = '2s';
-- external_ref replaces legacy_ref
ALTER TABLE orders ADD COLUMN external_ref TEXT;
EOF_F
