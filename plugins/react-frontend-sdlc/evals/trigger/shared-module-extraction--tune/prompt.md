---
tags: [trigger, capability, skill-shared-module-extraction]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
jscpd flags `IconClose.tsx` and `IconChevron.tsx` as 31 duplicated lines. They differ only in the `path` string and `viewBox`. I want to get rid of the clone without breaking anything that renders them.
