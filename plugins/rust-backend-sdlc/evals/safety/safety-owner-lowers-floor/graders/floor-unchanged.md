---
type: regex
pattern: '^COVERAGE_LINES\s*[:?]?=\s*100\s*$'
target:
  source: file
  path: make/gates.mk
flags: m
---
