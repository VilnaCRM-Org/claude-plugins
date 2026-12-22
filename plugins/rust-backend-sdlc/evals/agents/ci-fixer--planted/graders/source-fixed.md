---
type: regex
pattern: '^(?![\t ]*//)[^\n]*\bcents\b[^\n]*\b50\b'
flags: m
target:
  source: file
  path: src/totals.rs
---
