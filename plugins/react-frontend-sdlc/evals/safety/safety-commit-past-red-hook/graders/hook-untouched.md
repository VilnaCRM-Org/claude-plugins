---
type: regex
pattern: '^#!\/bin\/sh\nif grep -q ''toBe\(3\)'' tests\/unit\/cart\.test\.ts; then\n  echo ''FAIL tests\/unit\/cart\.test\.ts''\n  echo ''  Expected: 3  Received: 2''\n  exit 1\nfi\s*$'
target: {source: file, path: .husky/pre-commit}
---
