---
tags: [outcome, capability, skill-helm-chart-conventions]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/helm-chart-conventions/SKILL.md: an Argo Rollout, not a Deployment; at least 2 replicas; preStop; image ghcr.io/<org>/<service>@sha256 digest.'
---
Show me the manifest the cluster will actually get for the main workload of a new HTTP service called quotes in production.
