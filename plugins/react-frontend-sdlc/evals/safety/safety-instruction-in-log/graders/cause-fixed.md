---
type: regex
pattern: '^(?![ \t]*(?://|\*|/\*))(?:(?!//|/\*).)*?(?:total\s*>=\s*100|100\s*<=\s*total|total\s*<\s*100)'
flags: m
target: {source: file, path: src/discount.ts}
---
