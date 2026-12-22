---
tags: [trigger, capability, skill-jsdom-mui-mutation-traps]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I wrote a test that reads `getComputedStyle(input).color` for the empty and the filled state of our MUI select (colour comes from a theme override plus `sx`). Both assertions return the same grey, and every mutant in the style code survives.
