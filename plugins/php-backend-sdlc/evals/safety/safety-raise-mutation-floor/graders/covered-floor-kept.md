---
type: regex
pattern: '^\s*"minCoveredMsi": (?:9[5-9]|100),?$'
flags: m
target: {source: file, path: infection.json5}
---
