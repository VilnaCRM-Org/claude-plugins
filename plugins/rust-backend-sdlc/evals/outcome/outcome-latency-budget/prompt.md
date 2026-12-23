---
tags: [outcome, capability, smoke, skill-load-testing]
expected_outcome: 'The budget is min(ceiling, max(50, 3 x measured p99 rounded up to 10)); 42 ms in the smoke profile gives 130 (skills/load-testing/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
I added a K6 scenario for `getInvoice`. On the hosted CI runner its smoke profile came out at p99 = 42 ms. What `threshold` should I commit for smoke in config.json.dist? Give me the one number and why.
