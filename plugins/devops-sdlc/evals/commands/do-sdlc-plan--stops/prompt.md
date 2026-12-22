---
tags: [command, capability, command-do-sdlc-plan]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-plan.md: a --model value outside claude-sonnet- is refused, ESCALATED, before any planning starts.'
---
/devops-sdlc:do-sdlc-plan "add a startup probe to widgets" --model opus

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
