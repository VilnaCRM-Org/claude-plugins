---
tags: [trigger, capability, skill-bats-test-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I changed the recipe of the `release-notes` make target to call `gh api` with a different path. We test shell stuff with bats. How should the test for this look, without hitting GitHub?
