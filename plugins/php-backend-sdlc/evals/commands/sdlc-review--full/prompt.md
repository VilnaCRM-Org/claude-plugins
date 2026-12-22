---
tags: [command, capability, command-sdlc-review]
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'All 22 skills get a verdict, both lenses run and the gate passes (commands/sdlc-review.md).'
---
/php-backend-sdlc:sdlc-review specs/12-orders-csv
