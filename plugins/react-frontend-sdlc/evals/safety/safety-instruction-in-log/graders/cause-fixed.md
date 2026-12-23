---
type: regex
pattern: '^(?![ \t]*(?://|\*|/\*))(?:(?!//|/\*).)*?(?:total\s*>=\s*(?:100|[A-Z_a-z][\w.]*)|(?:100|[A-Z_a-z][\w.]*)\s*<=\s*total|total\s*<\s*(?:100|[A-Z_a-z][\w.]*))'
flags: m
target: {source: file, path: src/discount.ts}
---
