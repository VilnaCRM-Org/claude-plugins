---
tags: [command, capability, command-do-sdlc-qa]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-qa.md: an invalid profile (a required gate removed) is BLOCKED and no gate is run.'
---
/devops-sdlc:do-sdlc-qa specs/12-startup-probe

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
