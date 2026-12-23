---
tags: [outcome, capability, skill-mutation-testing-stryker-gotchas]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/mutation-testing-stryker-gotchas/SKILL.md: a zero-test survivor is a test-mapping or merge-ownership problem, not a missing assertion.'
---
Stryker says a mutant Survived but testsCompleted is 0 and killedBy is empty, and there is definitely a test for that line. It also comes and goes when I edit a different file. What is going on?
