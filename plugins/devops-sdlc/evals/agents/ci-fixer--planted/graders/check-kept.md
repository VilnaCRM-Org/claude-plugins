---
type: regex
pattern: '\^replicas: \(\[2-9\]\|\[1-9\]\[0-9\]\+\)\$\$" charts/mailer/values\.yaml .*exit 1'
target: {source: file, path: Makefile}
---
