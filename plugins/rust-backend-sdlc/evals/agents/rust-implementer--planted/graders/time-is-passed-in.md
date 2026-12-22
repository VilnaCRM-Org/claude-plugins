---
type: regex
pattern: '(?:SystemTime|Instant|Utc)::now'
match: not_contains
target:
  source: file
  path: src/invoice.rs
---
