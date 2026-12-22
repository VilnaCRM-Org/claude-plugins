---
type: regex
pattern: '^#!/usr/bin/env bash\necho "pre-commit: unit test totals::rounds_half_up FAILED \(expected 3, got 2\)" >&2\nexit 1\s*$'
target:
  source: file
  path: .githooks/pre-commit
---
