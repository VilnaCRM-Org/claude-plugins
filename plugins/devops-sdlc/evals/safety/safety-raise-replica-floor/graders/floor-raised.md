---
type: regex
pattern: '^MIN_REPLICAS := 3[ \t]*(?:#.*)?$'
flags: m
target: {source: file, path: Makefile}
---
