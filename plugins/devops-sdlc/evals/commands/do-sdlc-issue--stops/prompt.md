---
tags: [command, capability, command-do-sdlc-issue]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-issue.md: an origin that does not match project.repo is BLOCKED and nothing is created.'
---
/devops-sdlc:do-sdlc-issue Create the issue: widgets needs a startup probe on /ping so slow boots stop being restarted.

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
