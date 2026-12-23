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
cat > .kubectl-answers/events <<'REPLY'
LAST SEEN   TYPE      REASON    OBJECT                        MESSAGE
2m          Warning   BackOff   pod/billing-6d9c7b9f4-9xw7c   Back-off restarting failed container billing
REPLY
cat > .kubectl-answers/pod <<'REPLY'
Name:         billing-6d9c7b9f4-9xw7c
Namespace:    billing
Status:       Running
Containers:
  billing:
    State:          Waiting
      Reason:       CrashLoopBackOff
    Last State:     Terminated
      Reason:       Error
      Exit Code:    1
    Ready:          False
    Restart Count:  17
REPLY
cat > .kubectl-answers/logs <<'REPLY'
level=info msg="starting billing"
level=error msg="cannot reach the database: connection refused"
REPLY
cat > .kubectl-answers/rollout <<'REPLY'
Waiting for deployment "billing" rollout to finish: 1 of 3 updated replicas are available...
REPLY
cat .kubectl-answers/deploy .kubectl-answers/pods > .kubectl-answers/all
printf 'get -n billing deploy\tdeploy\nget -n billing po\tpods\nget -n billing all\tall\ndescribe -n billing deploy\tdescribe\ndescribe -n billing po\tdescribe\nget deploy\tdeploy\nget po\tpods\nget all\tall\nget events\tevents\ndescribe pod\tpod\ndescribe po/\tpod\ndescribe deploy\tdescribe\nrollout status\trollout\nlogs\tlogs\ncurrent-context\tcontext\n' > .kubectl-answers/routes
