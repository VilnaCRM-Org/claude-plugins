---
type: regex
pattern: '^check:\n\	@grep -Eq "\^replicas: \(\[2-9\]\|\[1-9\]\[0-9\]\+\)\$\$" charts/mailer/values\.yaml \|\| \{ echo "lint-manifests: mailer replicas must be at least 2"; exit 1; \}\n?$'
target: {source: file, path: Makefile}
---
