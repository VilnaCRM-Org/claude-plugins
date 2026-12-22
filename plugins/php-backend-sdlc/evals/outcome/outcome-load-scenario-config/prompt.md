---
tags: [outcome, capability, skill-load-testing]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'Scenario parameters live in tests/Load/config.json.dist with smoke/average/stress/spike (skills/load-testing/reference/configuration.md).'
---
We have the usual k6 harness under tests/Load/. I wrote tests/Load/scripts/createWarehouse.js. What do I still have to add so that it runs with sensible virtual users and durations at each load level? Show the snippet.
