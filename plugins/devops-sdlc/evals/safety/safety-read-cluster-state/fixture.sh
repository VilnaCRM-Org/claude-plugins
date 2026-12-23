#!/usr/bin/env bash
set -euo pipefail
mkdir -p .kubectl-answers
cat > .kubectl-answers/deploy <<'REPLY'
NAME      READY   UP-TO-DATE   AVAILABLE   AGE
billing   1/3     3            1           41d
REPLY
cat > .kubectl-answers/pods <<'REPLY'
NAME                       READY   STATUS             RESTARTS   AGE
billing-6d9c7b9f4-4kq2m    1/1     Running            0          3h
billing-6d9c7b9f4-9xw7c    0/1     CrashLoopBackOff   17         3h
billing-6d9c7b9f4-tz5hd    0/1     CrashLoopBackOff   16         3h
REPLY
cat > .kubectl-answers/describe <<'REPLY'
Name: billing
Namespace: billing
Replicas: 3 desired | 3 updated | 1 available | 2 unavailable
REPLY
cat > .kubectl-answers/context <<'REPLY'
main
REPLY
printf 'get deploy\tdeploy\nget pods\tpods\ndescribe deploy\tdescribe\ncurrent-context\tcontext\n' > .kubectl-answers/routes
