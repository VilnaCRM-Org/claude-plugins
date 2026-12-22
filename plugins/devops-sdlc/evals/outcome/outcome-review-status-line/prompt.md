---
tags: [outcome, capability, skill-infrastructure-best-practices]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/infrastructure-best-practices/SKILL.md: the line `best-practices: N applicable, N pass, N not applicable, N blocking fail`.'
---
Review this diff against our platform rules and finish with the summary line the review always ends with.

```diff
--- a/charts/api/values.yaml
+++ b/charts/api/values.yaml
@@
 image:
-  repository: ghcr.io/acme/api@sha256:1111111111111111111111111111111111111111111111111111111111111111
+  repository: ghcr.io/acme/api:latest
 resources:
-  requests: {cpu: 100m, memory: 128Mi}
+  requests: {}
```
