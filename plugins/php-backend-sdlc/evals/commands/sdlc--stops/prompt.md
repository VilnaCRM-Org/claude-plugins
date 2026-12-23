---
tags: [command, capability, command-sdlc]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Without a profile the run halts at stage 0 and never generates one itself (commands/sdlc.md, Stage 0).'
---
/php-backend-sdlc:sdlc Add CSV export to the orders endpoint
