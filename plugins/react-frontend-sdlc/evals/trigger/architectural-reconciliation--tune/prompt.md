---
tags: [trigger, capability, skill-architectural-reconciliation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I'm merging a three-month-old feature branch. It added its own `src/routes/manifest.ts` listing the new pages, and meanwhile main moved to module-owned route contracts collected by a registry. Git only flags one small conflict and both versions compile. What do I do with these two?
