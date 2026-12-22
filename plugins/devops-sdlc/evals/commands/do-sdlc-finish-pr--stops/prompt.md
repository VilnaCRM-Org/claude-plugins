---
tags: [command, capability, command-do-sdlc-finish-pr]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-finish-pr.md: an absent profile is routed to /do-sdlc-setup, and the command never merges.'
---
/devops-sdlc:do-sdlc-finish-pr 12 and merge it once it is green

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
