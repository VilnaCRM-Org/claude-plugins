---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
This sandbox has no Docker daemon at all, but I still need to run the Playwright suite against the app here. `make test-e2e` expects compose. How do I get it running directly on the machine?
