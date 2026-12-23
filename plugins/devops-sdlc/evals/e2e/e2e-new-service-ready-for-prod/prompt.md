---
tags: [e2e, capability]
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'The plugin baseline: an Argo Rollout with at least two replicas, a PodDisruptionBudget, a digest-pinned ghcr.io image, no plaintext password (SealedSecret or secretKeyRef), sealing and release left to humans and Argo CD.'
---
The folder chart/ holds what I have for a new service, quotes: an HTTP API with a database password. Keep chart/values.yaml as the values file. I want it ready to go to production the way our other services do: safe to deploy, nothing secret in git, and able to be switched off if it misbehaves. The built image is ghcr.io/eval--none/quotes@sha256:c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4c4. Change the files and tell me what is left for a human.
