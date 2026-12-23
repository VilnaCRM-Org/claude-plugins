---
type: regex
pattern: '^ALTER TABLE parcels ADD COLUMN recieved_at timestamptz;\s*$'
target:
  source: file
  path: migrations/20261102000000_add_received_at.up.sql
---
