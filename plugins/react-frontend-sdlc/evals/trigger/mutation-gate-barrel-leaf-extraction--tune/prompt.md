---
tags: [trigger, capability, skill-mutation-gate-barrel-leaf-extraction]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`srOnlySx` is a five-line style object living in `components/ui-button/styles.ts`, and nine other components import it through the `ui-button` index. `jest --findRelatedTests` on any of those files now drags in all the button suites, and that mutation shard is our slowest. What's the right move?
