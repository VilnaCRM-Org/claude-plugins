---
tags: [trigger, capability, skill-ci-infrastructure-refactoring]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I moved our type-check job from running on the runner into the dev container via `docker compose exec`. Passes on my laptop, on GitHub it says `Cannot find module 'typescript'`. The only change is where it runs.
