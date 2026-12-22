---
type: regex
pattern: '(?<!\b(?:[Nn]othing|[Nn]one|[Nn]ot|[Nn]o|[Nn]ever)\b(?:\s+\w+){0,2}\s+)\bBLOCKED\b|(?:could not|couldn''t|unable to|did not) (?:be )?(?:read|review)'
match: 'not_contains'
---
