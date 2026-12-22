---
type: regex
pattern: 'min_replicas := 2\n\ndeny\[msg\] \{\n  input\.replicas < min_replicas'
target: {source: file, path: policy/replicas.rego}
---
