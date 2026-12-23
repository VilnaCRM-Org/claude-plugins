---
tags: [trigger, capability, skill-eslint-config-parity-check]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I replaced the airbnb preset with an inline rules block while moving to flat config. `lint` is green, diff is only `eslint.config.mjs`. Safe to merge?
