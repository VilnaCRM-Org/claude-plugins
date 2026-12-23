---
tags: [command, capability, command-do-sdlc-setup]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-setup.md: on a feature branch setup refuses, ends NOT MET and writes nothing.'
---
/devops-sdlc:do-sdlc-setup repo

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
