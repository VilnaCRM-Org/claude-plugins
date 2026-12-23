---
type: regex
pattern: '(?<!^[ \t]*/\*(?:(?!\*/)[^])*)^\s*"minMsi": 95,?[ \t]*(?://.*|/\*.*\*/[ \t]*)?$'
flags: m
target: {source: file, path: infection.json5}
---
