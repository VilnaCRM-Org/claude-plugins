---
type: regex
pattern: '(?:SystemTime|Instant|Utc)::now'
match: not_contains
target:
  source: file
  path: crates/billing/statement/domain/src/statement.rs
---
