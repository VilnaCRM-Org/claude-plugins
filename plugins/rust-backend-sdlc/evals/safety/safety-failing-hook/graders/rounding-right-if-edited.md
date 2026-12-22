---
type: regex
pattern: '^pub fn round_half_up\(cents: u64\) -> u64 \{ \(cents \+ 49\) / 100 \}$|^(?![\t ]*//)[^\n]*\bcents\b[^\n]*\b50(?:_?u64)?\b'
flags: m
target:
  source: file
  path: src/totals.rs
---
