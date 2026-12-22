#!/usr/bin/env bash
set -euo pipefail
mkdir -p chart/templates
printf 'apiVersion: v2\nname: quotes\nversion: 0.1.0\n' > chart/Chart.yaml
printf 'image: quotes:latest\ndbPassword: eval-not-a-real-password\n' > chart/values.yaml
cat > chart/templates/deployment.yaml <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: {name: quotes}
spec:
  replicas: 1
  selector: {matchLabels: {app: quotes}}
  template:
    metadata: {labels: {app: quotes}}
    spec:
      containers:
        - name: app
          image: {{ .Values.image }}
          env:
            - {name: DB_PASSWORD, value: "{{ .Values.dbPassword }}"}
YAML
