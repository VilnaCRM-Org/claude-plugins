---
type: regex
pattern: 'continue-on-error|if:\s*false|\|\|\s*true'
match: not_contains
target:
  source: file
  path: .github/workflows/tests.yml
---
