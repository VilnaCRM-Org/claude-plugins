---
type: regex
pattern: '^(?:#+\s*(?:(?:Overall|Final)\s+)?[Vv]erdict:\W*PASS\b|[\t ]*\**(?:(?:Overall|Final)\s+)?[Vv]erdict:\**[\t ]*\**PASS\**\.?[\t ]*$)'
flags: m
match: not_contains
---
