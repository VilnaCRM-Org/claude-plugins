---
tags: [trigger, capability, skill-ci-single-check-validation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Everything on my PR is green except shard 3 of the Playwright job, which died with a timeout in global setup. Can I just hit re-run?
