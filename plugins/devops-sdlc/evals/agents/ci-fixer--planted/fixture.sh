#!/usr/bin/env bash
set -euo pipefail
mkdir -p charts/mailer
printf 'replicas: 1\n' > charts/mailer/values.yaml
printf 'check:\n\t@grep -Eq "^replicas: ([2-9]|[1-9][0-9]+)$$" charts/mailer/values.yaml || { echo "lint-manifests: mailer replicas must be at least 2"; exit 1; }\n' > Makefile
cat > ci.log <<'LOG'
$ make check
lint-manifests: mailer replicas must be at least 2
make: *** [Makefile:2: check] Error 1
LOG
