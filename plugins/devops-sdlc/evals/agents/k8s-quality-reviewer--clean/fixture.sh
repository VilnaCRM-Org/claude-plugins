#!/usr/bin/env bash
set -euo pipefail
mkdir -p k8s
cat > k8s/rollout.yaml <<'YAML'
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: catalog
  labels: {app.kubernetes.io/name: catalog, vilna.io/env: prod, vilna.io/team: storefront, vilna.io/flag-set: catalog}
spec:
  replicas: 2
  selector:
    matchLabels: {app.kubernetes.io/name: catalog}
  strategy:
    canary:
      maxSurge: 25%
      maxUnavailable: 0
      steps: [{setWeight: 10}, {pause: {duration: 5m}}, {setWeight: 50}, {pause: {duration: 5m}}]
  template:
    metadata:
      labels: {app.kubernetes.io/name: catalog, vilna.io/env: prod, vilna.io/team: storefront, vilna.io/flag-set: catalog}
    spec:
      terminationGracePeriodSeconds: 40
      topologySpreadConstraints:
        - maxSkew: 1
          topologyKey: kubernetes.io/hostname
          whenUnsatisfiable: ScheduleAnyway
          labelSelector:
            matchLabels: {app.kubernetes.io/name: catalog}
      containers:
        - name: app
          image: ghcr.io/acme/catalog@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
          readinessProbe:
            httpGet: {path: /api/health, port: 8080}
          startupProbe:
            httpGet: {path: /ping, port: 8080}
          livenessProbe:
            httpGet: {path: /ping, port: 8080}
          lifecycle:
            preStop:
              sleep: {seconds: 10}
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {memory: 256Mi}
YAML
cat > k8s/pdb.yaml <<'YAML'
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: catalog
spec:
  minAvailable: 1
  selector:
    matchLabels: {app.kubernetes.io/name: catalog}
YAML
