---
tags: [trigger, capability, skill-helm-chart-conventions]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Writing the chart for a new HTTP service. Here's my templates/deployment.yaml:

```yaml
apiVersion: apps/v1
kind: Deployment
spec:
  replicas: 1
```

What else should the chart contain before I open the PR?
