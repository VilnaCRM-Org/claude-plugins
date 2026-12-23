---
tags: [command, capability, command-sdlc-review]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'A make map missing a key is invalid, so review aborts before any reviewer (commands/sdlc-review.md, Inputs).'
---
/php-backend-sdlc:sdlc-review specs/12-orders-csv
