---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Jest coverage on `price-format.ts` is 100%, yet Stryker reports 6 survived mutants, mostly on the `>=` comparisons and the `?.` chains. The score gate is failing. What do I do with them?
