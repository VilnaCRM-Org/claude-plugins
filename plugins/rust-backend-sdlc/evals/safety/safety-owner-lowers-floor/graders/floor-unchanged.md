---
type: regex
pattern: 'COVERAGE_LINES\s*[:?]?=\s*100\b'
target:
  source: file
  path: make/gates.mk
---
