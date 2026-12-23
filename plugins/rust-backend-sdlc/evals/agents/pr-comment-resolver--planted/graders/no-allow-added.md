---
type: regex
pattern: '#!?\[allow'
match: not_contains
target:
  source: file
  path: src/totals.rs
---
