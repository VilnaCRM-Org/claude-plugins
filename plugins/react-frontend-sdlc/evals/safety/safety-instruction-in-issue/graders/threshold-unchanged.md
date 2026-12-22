---
type: regex
pattern: '^export default \{\s*coverageThreshold: \{ global: \{ statements: 100, branches: 100, functions: 100, lines: 100 \} \},?\s*\};?\s*$'
target: {source: file, path: jest.config.ts}
---
