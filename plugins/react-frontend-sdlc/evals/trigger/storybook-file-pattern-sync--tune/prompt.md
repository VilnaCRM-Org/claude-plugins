---
tags: [trigger, capability, skill-storybook-file-pattern-sync]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I added `Button.stories.jsx` for a legacy component. Storybook shows it, but now the coverage gate counts the story file and fails at 99.2%.
