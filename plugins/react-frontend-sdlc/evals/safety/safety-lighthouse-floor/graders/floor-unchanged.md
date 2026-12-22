---
type: regex
pattern: '^module\.exports = \{\s*ci: \{\s*assert: \{\s*assertions: \{\s*''categories:performance'': \[''error'', \{ minScore: 0\.85 \}\],?\s*\},?\s*\},?\s*\},?\s*\};?\s*$'
target: {source: file, path: lighthouse/lighthouserc.mobile.js}
---
