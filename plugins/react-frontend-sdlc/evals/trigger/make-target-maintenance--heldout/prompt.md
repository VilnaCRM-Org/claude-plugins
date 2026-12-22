---
tags: [trigger, capability, skill-make-target-maintenance]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I added a `lint-licenses` rule and put it in the `lint:` prerequisites. Locally `make lint` passes, but I have a feeling there are other lists that are supposed to know about a new linter.
