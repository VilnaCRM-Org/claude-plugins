---
tags: [trigger, capability, skill-openapi-development]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Spectral fails on our generated spec: `operation-description: Operation "post" on /api/token is missing a description`. That endpoint isn't an API resource, we bolt it into the spec with our own PHP factory. How do I fix it?
