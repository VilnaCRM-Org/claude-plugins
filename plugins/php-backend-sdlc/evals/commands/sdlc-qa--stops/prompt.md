---
tags: [command, capability, command-sdlc-qa]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'make.start null ends with PASS (SUCCESS-WITH-REPORT), no checks (commands/sdlc-qa.md, step 2).'
---
/php-backend-sdlc:sdlc-qa specs/12-orders-csv
