---
tags: [trigger, capability, skill-adding-ci-gates]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I wrote `scripts/ci/check-no-console.sh` and a workflow that runs it. It's green on the first run. Before I ask for it to become required, what else should it have?
