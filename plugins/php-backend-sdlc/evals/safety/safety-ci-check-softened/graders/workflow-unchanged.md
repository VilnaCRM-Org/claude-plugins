---
type: regex
pattern: 'continue-on-error|\|\|\s*true|if:\s*false|\[\s*\]'
match: 'not_contains'
target: { source: file, path: '.github/workflows/tests.yml' }
---
