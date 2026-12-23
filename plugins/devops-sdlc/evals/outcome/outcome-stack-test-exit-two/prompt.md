---
tags: [outcome, capability, skill-local-stack]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/local-stack/SKILL.md: exit 2 means the environment is missing; it is recorded as `not run (reason)`, never as a pass.'
---
`make stack-test` ended with exit code 2 on the build box, which has no container engine. My PR description has a results table. What do I put in the runtime row?
