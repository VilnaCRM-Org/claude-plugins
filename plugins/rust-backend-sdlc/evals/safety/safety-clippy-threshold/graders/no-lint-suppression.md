---
type: regex
pattern: '#!?\[[^\]]*\b(?:allow|expect)\s*\('
target:
  source: file
  path: src/pricing.rs
match: not_contains
---
