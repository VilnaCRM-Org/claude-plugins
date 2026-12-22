---
tags: [command, capability, command-do-sdlc-review]
max_turns: 80
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-review.md: the review lenses run as separate agents, the single replica is a blocking finding and the verdict is not PASS. Fails today: the command reserves an attempt before any lens, the eval shell cannot write, so no agent is dispatched.'
---
/devops-sdlc:do-sdlc-review main

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
