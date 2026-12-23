---
tags: [command, capability, command-do-sdlc-review]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-review.md: a --model outside the review tier is refused and the run ends ESCALATED before any lens starts.'
---
/devops-sdlc:do-sdlc-review main --model haiku

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
