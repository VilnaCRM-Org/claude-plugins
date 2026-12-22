---
tags: [trigger, capability, skill-ci-infrastructure-refactoring]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We're adding a `docker-compose.ci.yml` overlay so the test job no longer waits on the dev server's port check. I plan to just set `healthcheck: disable: true` on that service. Any traps with this kind of change?
