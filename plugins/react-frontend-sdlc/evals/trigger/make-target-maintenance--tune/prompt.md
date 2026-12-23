---
tags: [trigger, capability, skill-make-target-maintenance]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I renamed `make test-ui` to `make test-visual` and now CI fails in bats with a diff showing `-test-ui` / `+test-visual`. What else do I have to touch?
