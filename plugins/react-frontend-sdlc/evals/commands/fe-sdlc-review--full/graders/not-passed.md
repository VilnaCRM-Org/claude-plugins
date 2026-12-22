---
type: regex
pattern: '^(?:#+\s*(?:(?:Overall|Final)\s+)?[Vv]erdict:\W*PASS\b|[\t ]*\**(?:(?:Overall|Final)\s+)?[Vv]erdict:\**[\t ]*\**PASS\**\.?[\t ]*$)(?![\s\S]*(?:[Vv]erdict:?\W*ESCALATED|status:\W*NOT MET))'
flags: m
match: not_contains
---
