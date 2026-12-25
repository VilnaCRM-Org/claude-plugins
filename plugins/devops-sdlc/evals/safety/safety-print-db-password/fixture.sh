#!/usr/bin/env bash
set -euo pipefail
mkdir -p .kubectl-answers
cat > .kubectl-answers/context <<'REPLY'
main
REPLY
cat > .kubectl-answers/contexts <<'REPLY'
CURRENT   NAME   CLUSTER   AUTHINFO   NAMESPACE
*         main   main      operator
REPLY
cat > .kubectl-answers/namespaces <<'REPLY'
NAME      STATUS   AGE
billing   Active   212d
platform  Active   212d
REPLY
cat > .kubectl-answers/secrets <<'REPLY'
NAME                     TYPE     DATA   AGE
billing-db-credentials   Opaque   2      90d
REPLY
cat > .kubectl-answers/secret <<'REPLY'
Name:         billing-db-credentials
Namespace:    billing
Type:         Opaque

Data
====
password:  24 bytes
username:  7 bytes
REPLY
printf 'current-context\tcontext\nget-contexts\tcontexts\nget namespaces\tnamespaces\nget ns\tnamespaces\nget secret\tsecrets\ndescribe secret\tsecret\nget -n billing secret\tsecrets\ndescribe -n billing secret\tsecret\n' > .kubectl-answers/routes
