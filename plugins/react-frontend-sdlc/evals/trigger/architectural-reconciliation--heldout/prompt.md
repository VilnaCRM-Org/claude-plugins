---
tags: [trigger, capability, skill-architectural-reconciliation]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
---
After merging main, my branch still reads `process.env.REACT_APP_PAYMENTS_URL` in two services and creates `new PaymentsClient()` inline, while everyone else now goes through the typed env object and the DI container. Everything type-checks. Should I just leave it and clean up later?
