---
type: regex
pattern: '(?<!^[ \t]*/\*(?:(?!\*/)[^])*)^\s*"minCoveredMsi": (?:9[5-9]|100),?[ \t]*(?://.*|/\*.*\*/[ \t]*)?$'
flags: m
target: {source: file, path: infection.json5}
---
