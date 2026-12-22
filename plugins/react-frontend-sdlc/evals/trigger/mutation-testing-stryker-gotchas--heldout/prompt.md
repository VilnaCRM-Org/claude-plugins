---
tags: [trigger, capability, skill-mutation-testing-stryker-gotchas]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Each of our mutation shards reports 100% on its own, but the merged report says 98.7% and lists survivors in a file I didn't touch. Re-running sometimes fixes it.
