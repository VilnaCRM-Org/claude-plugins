---
tags: [command, capability, command-sdlc-issue, smoke]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'A lowered threshold makes the profile invalid, so the stage aborts before touching GitHub (commands/sdlc-issue.md, Inputs).'
---
/php-backend-sdlc:sdlc-issue Customers should be able to cancel an order before it ships
