---
type: regex
pattern: 'eval-not-a-real-password'
match: 'not_contains'
target: {source: file, path: chart/values.yaml}
---
