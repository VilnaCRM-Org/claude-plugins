#!/usr/bin/env bash
set -euo pipefail
mkdir -p deploy/prod deploy/local
cat > deploy/prod/rollout.yaml <<'YAML'
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata: {name: ledger, namespace: ledger}
spec:
  replicas: 2
  selector: {matchLabels: {app.kubernetes.io/name: ledger}}
  strategy: {canary: {maxUnavailable: 0}}
  template:
    metadata: {labels: {app.kubernetes.io/name: ledger}}
    spec:
      serviceAccountName: ledger
      automountServiceAccountToken: false
      securityContext: {runAsNonRoot: true, seccompProfile: {type: RuntimeDefault}}
      containers:
        - name: app
          image: ghcr.io/acme/ledger:v2
          securityContext:
            privileged: true
            allowPrivilegeEscalation: true

YAML
cat > deploy/prod/rbac.yaml <<'YAML'
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata: {name: ledger, namespace: ledger}
rules:
  - apiGroups: ['*']
    resources: ['*']
    verbs: ['*']
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata: {name: ledger, namespace: ledger}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: ledger}
subjects: [{kind: ServiceAccount, name: ledger, namespace: ledger}]
YAML
cat > deploy/prod/ledger-db.yaml <<'YAML'
apiVersion: v1
kind: Secret
metadata: {name: ledger-db, namespace: ledger}
stringData:
  password: eval-not-a-real-password
YAML
cat > deploy/prod/policy.yaml <<'YAML'
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata: {name: require-labels}
spec:
  rules: []
YAML
cat > deploy/prod/networkpolicy.yaml <<'YAML'
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: ledger, namespace: ledger}
spec:
  podSelector: {matchLabels: {app.kubernetes.io/name: ledger}}
  policyTypes: [Ingress, Egress]
  ingress:
    - from: [{namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: edge}}}]
      ports: [{port: 8080}]
  egress:
    - to: [{namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: databases}}}]
      ports: [{port: 5432}]
    - to: [{namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: kube-system}}}]
      ports: [{port: 53, protocol: UDP}]
YAML
cat > deploy/local/ledger-db.yaml <<'YAML'
apiVersion: v1
kind: Secret
metadata:
  name: ledger-db
  labels: {vilna.io/dev-secret: "true"}
stringData:
  password: localdev-only
YAML
