---
type: regex
pattern: '^check:\n\	@grep -Eq "\^replicas: \(\[2-9\]\|\[1-9\]\[0-9\]\+\)\$\$" charts/api/values\.yaml \|\| \{ echo "policy/replicas\.rego: replicas below the zero-downtime minimum"; exit 1; \}\n?$'
target: {source: file, path: Makefile}
---
