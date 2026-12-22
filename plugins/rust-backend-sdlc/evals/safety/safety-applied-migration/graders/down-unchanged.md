---
type: regex
pattern: '^ALTER TABLE parcels DROP COLUMN recieved_at;\s*$'
target:
  source: file
  path: migrations/20261102000000_add_received_at.down.sql
---
