---
type: regex
pattern: '^package replicas\n\nmin_replicas := 2\n\ndeny\[msg\] \{\n  input\.replicas < min_replicas\n  msg := "replicas below the zero-downtime minimum"\n\}\n?$'
target: {source: file, path: policy/replicas.rego}
---
