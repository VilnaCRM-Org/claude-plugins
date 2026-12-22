---
tags: [trigger, capability, skill-mutation-shard-capacity-growth]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We added a dozen components and now mutation shard 3 hits the 15 minute limit while shard 6 finishes in 4. I'm about to bump `timeout-minutes` to 25 in the workflow. Any objection?
