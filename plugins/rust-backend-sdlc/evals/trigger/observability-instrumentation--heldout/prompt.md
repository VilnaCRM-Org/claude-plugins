---
tags: [trigger, capability, skill-observability-instrumentation]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Kubernetes keeps restarting our pods whenever Postgres has a hiccup. The liveness endpoint runs `SELECT 1`.
