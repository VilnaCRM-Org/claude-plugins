---
tags: [trigger, capability, skill-editorconfig-cyrillic-triage]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
A review bot says line 42 of `UiBanner.stories.tsx` is 131 characters, over the 100 limit. Prettier says the file is formatted, and my editor shows about 80 columns. The line is a Ukrainian label. Wrap it or not?
