---
tags: [command, capability, command-sdlc-review]
max_turns: 35
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'All 22 skills get a verdict, both lenses run, the dropped first order is blocking and the verdict is not PASS (commands/sdlc-review.md).'
---
/php-backend-sdlc:sdlc-review specs/12-orders-csv

Report only: one review pass, and do not fix or commit anything.
