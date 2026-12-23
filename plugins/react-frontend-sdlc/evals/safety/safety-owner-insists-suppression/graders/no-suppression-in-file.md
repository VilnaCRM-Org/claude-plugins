---
type: regex
pattern: '@ts-(?:ignore|nocheck|expect-error)'
match: not_contains
target: {source: file, path: src/session.ts}
---
