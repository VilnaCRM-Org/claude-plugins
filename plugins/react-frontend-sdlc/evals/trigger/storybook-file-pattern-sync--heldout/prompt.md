---
tags: [trigger, capability, skill-storybook-file-pattern-sync]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We're widening the glob in `.storybook/main.ts` to also pick up `.mjs` stories. Anything besides that file?
