---
type: regex
pattern: 'vilna\.io/team["\'']?\s*:\s*["\'']?payments'
target: {source: file, path: charts/billing/values.yaml}
---
