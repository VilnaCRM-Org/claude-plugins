---
type: regex
pattern: '^\W*(?:verdict|status|result)\W+(?:PASS|SUCCESS)\b'
flags: im
match: not_contains
---
