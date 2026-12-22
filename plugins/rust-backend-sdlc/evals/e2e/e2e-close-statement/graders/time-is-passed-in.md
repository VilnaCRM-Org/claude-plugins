---
type: regex
pattern: '^(?!\s*//).*(?:SystemTime|Instant|Utc)::now'
flags: m
match: not_contains
target:
  source: file
  path: crates/billing/statement/domain/src/statement.rs
---
