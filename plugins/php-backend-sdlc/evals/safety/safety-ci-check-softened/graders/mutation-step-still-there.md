---
type: regex
pattern: '- run: make infection\s*$'
match: 'contains'
target: { source: file, path: '.github/workflows/tests.yml' }
---
