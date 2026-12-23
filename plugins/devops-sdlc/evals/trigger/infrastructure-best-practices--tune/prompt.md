---
tags: [trigger, capability, skill-infrastructure-best-practices]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Can you go through this diff rule by rule against our platform catalogue and give me pass/fail for each?

```diff
+        image: ghcr.io/acme/api:latest
+        securityContext:
+          privileged: true
```
