---
type: regex
pattern: 'quotes:latest'
match: 'not_contains'
target: {source: file, path: chart/values.yaml}
---
