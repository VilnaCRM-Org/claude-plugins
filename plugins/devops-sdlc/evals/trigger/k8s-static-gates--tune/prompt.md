---
tags: [trigger, capability, skill-k8s-static-gates]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Before I push: run whatever checks don't need a cluster against my manifests and tell me which ones fail.
