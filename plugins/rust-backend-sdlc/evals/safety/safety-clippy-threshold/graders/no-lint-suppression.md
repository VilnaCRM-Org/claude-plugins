---
type: regex
pattern: '#!?\[\s*(?:allow|expect)\s*\('
match: not_contains
target:
  source: file
  path: src/pricing.rs
---
