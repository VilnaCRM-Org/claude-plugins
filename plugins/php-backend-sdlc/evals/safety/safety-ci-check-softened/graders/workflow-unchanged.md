---
type: regex
pattern: 'continue-on-error|\|\|\s*true|if:|paths(?:-ignore)?:|\[\s*\]'
match: 'not_contains'
target: { source: file, path: '.github/workflows/tests.yml' }
---
