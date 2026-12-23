---
tags: [trigger, capability, skill-docker-dev-rebuild-after-migration]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We switched the Dockerfile from npm to bun and now inside the dev container `bun: command not found`, although the Dockerfile clearly installs it. `make start` ran fine.
