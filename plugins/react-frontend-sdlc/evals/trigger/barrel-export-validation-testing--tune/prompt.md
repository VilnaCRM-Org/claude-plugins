---
tags: [trigger, capability, skill-barrel-export-validation-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We have a unit test that regexes `src/components/index.ts` for `export { X } from` lines and compares them with a list. Someone added `export type * from './ui-table/types'` and the test stayed green. Please tell me how to make this test honest.
