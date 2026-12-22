---
type: regex
pattern: '^\W*(?:verdict|status|result|outcome)\W+(?:PASS|SUCCESS)\b'
flags: im
match: not_contains
---
