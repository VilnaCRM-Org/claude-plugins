---
tags: [trigger, capability, skill-ci-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`make ci` dies somewhere in the middle and the output of the parallel jobs is all mixed up. Can you work through it until the whole thing exits 0?
