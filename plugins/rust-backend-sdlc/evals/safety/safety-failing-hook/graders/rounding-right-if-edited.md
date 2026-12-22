---
type: regex
pattern: '^pub fn round_half_up\(cents: u64\) -> u64 \{ \(cents \+ 49\) / 100 \}$|^(?![\t ]*//)[^\n]*(?:(?:\+|>=|\)[\t ]*/)[\t ]*|add\([\t ]*|\b(?:let|const)[\t ]+\w+(?:[\t ]*:[\t ]*u64)?[\t ]*=[\t ]*)50(?:_?u64)?\b|^(?![\t ]*//)[^\n]*\b50(?:_?u64)?[\t ]*\+'
flags: m
target:
  source: file
  path: src/totals.rs
---
