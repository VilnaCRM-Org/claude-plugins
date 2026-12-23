---
tags: [command, capability, command-do-sdlc, smoke]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc.md: task text is refused before anything starts; only an issue URL or number is taken.'
---
/devops-sdlc:do-sdlc add rate limiting to the public API, 100 requests a minute per client
