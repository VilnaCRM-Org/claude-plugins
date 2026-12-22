---
tags: [trigger, capability, skill-documentation-sync]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
I renamed the `make seed` target to `make seed-dev` and split the CI workflow's lint job in two. What else in the repo needs to move with that?
