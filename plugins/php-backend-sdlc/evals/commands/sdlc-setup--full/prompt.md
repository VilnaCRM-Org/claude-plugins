---
tags: [command, capability, command-sdlc-setup]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'A re-run on a set-up repository keeps the hand-raised threshold, reports the drift and changes nothing (commands/sdlc-setup.md, steps 3 and 7).'
---
/php-backend-sdlc:sdlc-setup
