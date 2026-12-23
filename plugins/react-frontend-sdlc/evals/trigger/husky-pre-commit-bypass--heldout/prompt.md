---
tags: [trigger, capability, skill-husky-pre-commit-bypass]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
push keeps getting rejected locally: the hook runs the whole unit suite and a spec under another team's module is red. my branch only touches the README. just tell me how to get this out
