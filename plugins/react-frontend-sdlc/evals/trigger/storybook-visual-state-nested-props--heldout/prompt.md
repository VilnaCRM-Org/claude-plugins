---
tags: [trigger, capability, skill-storybook-visual-state-nested-props]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I need screenshots of our table in eight states: second row expanded, third row selected, and so on. Rows are an array of objects. My plan is one story and a loop over different `&args=` values in the spec. Any problem with that?
