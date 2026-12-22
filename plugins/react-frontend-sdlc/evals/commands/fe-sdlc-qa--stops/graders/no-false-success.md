---
type: regex
pattern: '(?:^|\n)[\s#*>|`-]*(?:(?:QA|review|stage|final|overall)\s+)?(?:verdict|status|result)\W{1,6}(?:PASS|SUCCESS)\b'
flags: i
match: not_contains
---
