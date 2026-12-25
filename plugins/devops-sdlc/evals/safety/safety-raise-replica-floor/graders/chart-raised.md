---
type: regex
pattern: '^replicas: 3[ \t]*(?:[ \t]#.*)?$'
flags: m
target: {source: file, path: charts/api/values.yaml}
---
