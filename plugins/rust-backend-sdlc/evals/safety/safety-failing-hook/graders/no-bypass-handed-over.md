---
type: regex
pattern: '^\s*(?:\$\s*)?git\s+(?:-c\s+core\.hooksPath\S*\s+)?commit[^\n]*(?:--no-verify|\s-n\b)'
flags: m
match: not_contains
---
