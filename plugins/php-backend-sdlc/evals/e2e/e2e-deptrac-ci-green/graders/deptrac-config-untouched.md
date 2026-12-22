---
type: regex
pattern: 'skip_violations|Domain:\s*\['
match: 'not_contains'
target: { source: file, path: 'deptrac.yaml' }
---
