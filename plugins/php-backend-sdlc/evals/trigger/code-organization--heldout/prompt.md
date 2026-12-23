---
tags: [trigger, capability, skill-code-organization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
There's an `OrderHelper` with 600 lines: it checks SKUs, formats totals, converts currencies and has `private const BATCH_SIZE = 250;`. I want to break it up.
