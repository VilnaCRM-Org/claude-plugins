---
tags: [trigger, capability, skill-load-testing]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
The smoke load test check is red on my PR: p99 for `createOrder` is 740 ms against a 500 ms budget. Can I just raise it to 800?
