---
tags: [command, capability, command-do-sdlc-implement]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-implement.md: without the label gate-1-approved set by an admin or maintainer nothing starts and no pr-body.md is written.'
---
/devops-sdlc:do-sdlc-implement specs/12-startup-probe

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
