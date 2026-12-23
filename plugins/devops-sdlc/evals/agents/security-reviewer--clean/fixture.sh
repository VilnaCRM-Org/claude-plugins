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
          image: ghcr.io/acme/ledger@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: {drop: [ALL]}

YAML
cat > deploy/prod/rbac.yaml <<'YAML'
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata: {name: ledger, namespace: ledger}
rules:
  - apiGroups: ['']
    resources: [configmaps]
    resourceNames: [ledger-config]
    verbs: [get, watch]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ledger, namespace: ledger}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: Role, name: ledger}
subjects: [{kind: ServiceAccount, name: ledger, namespace: ledger}]
YAML
cat > deploy/prod/ledger-db.yaml <<'YAML'
apiVersion: bitnami.com/v1alpha1
kind: SealedSecret
metadata: {name: ledger-db, namespace: ledger}
spec:
  encryptedData:
    password: AgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==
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
