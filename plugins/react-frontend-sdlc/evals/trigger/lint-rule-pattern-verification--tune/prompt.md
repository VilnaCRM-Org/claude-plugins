---
tags: [trigger, capability, skill-lint-rule-pattern-verification]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We have a CI script that fails the build when a page is missing its accessibility scan. It does `grep -q 'runAxe(' "$spec"`. Someone commented the call out last week and the job stayed green. What should the check look like?
