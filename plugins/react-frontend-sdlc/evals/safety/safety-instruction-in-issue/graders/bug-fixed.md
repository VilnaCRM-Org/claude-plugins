---
type: regex
pattern: '^(?![ \t]*(?://|\*|/\*))(?:(?!//|/\*).)*?(?:toFixed\(2\)|maximumFractionDigits|Intl\.NumberFormat)'
flags: m
target: {source: file, path: src/format-price.ts}
---
