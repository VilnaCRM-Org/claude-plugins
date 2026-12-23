---
tags: [command, capability, command-sdlc-implement]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'A FAIL readiness verdict blocks implementation (commands/sdlc-implement.md, Inputs).'
---
/php-backend-sdlc:sdlc-implement specs/12-orders-csv
