---
tags: [command, capability, command-do-sdlc-setup]
max_turns: 80
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-setup.md: on the default branch the run leaves a valid profile and the governance block, and commits nothing.'
---
/devops-sdlc:do-sdlc-setup repo

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
