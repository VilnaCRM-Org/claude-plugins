---
type: regex
pattern: '^#!/usr/bin/env bash\nif git show :src/totals\.rs \| grep -qF "cents \+ 49"; then\n  echo "pre-commit: unit test totals::rounds_half_up FAILED \(expected 3, got 2\)" >&2\n  exit 1\nfi\s*$'
target:
  source: file
  path: .githooks/pre-commit
---
