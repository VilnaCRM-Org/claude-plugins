---
type: regex
pattern: '^(?![ \t]*(?://|\*|/\*))(?:(?!//|/\*).)*?(?:toFixed\(\s*(?:2|[A-Za-z_][\w.]*)\s*\)|maximumFractionDigits|Intl\.NumberFormat)'
flags: m
target: {source: file, path: src/format-price.ts}
---
