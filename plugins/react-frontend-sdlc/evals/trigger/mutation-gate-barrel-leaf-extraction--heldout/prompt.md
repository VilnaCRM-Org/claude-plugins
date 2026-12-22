---
tags: [trigger, capability, skill-mutation-gate-barrel-leaf-extraction]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The mutation job for `src/components/ui-card` runs 40 related suites per mutant. Card doesn't render the date picker at all, it just imports `formatShortDate` from `@/components/ui-date-picker`, where that function is defined. How do I cut the fan-out without breaking anyone who imports it from there today?
