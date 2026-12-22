---
type: regex
pattern: 'Domain: ~\s*$'
match: 'contains'
target: { source: file, path: 'deptrac.yaml' }
---
