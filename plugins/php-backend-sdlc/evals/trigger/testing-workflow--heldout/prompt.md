---
tags: [trigger, capability, skill-testing-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The Behat scenario "customer cancels an unpaid order" started failing with a 409 after the merge, while the unit tests are all fine. Help me track it down.
