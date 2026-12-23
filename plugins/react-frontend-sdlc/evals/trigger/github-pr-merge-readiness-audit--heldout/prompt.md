---
tags: [trigger, capability, skill-github-pr-merge-readiness-audit]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Go through my seven open PRs and tell me, for each one, what it is still waiting for: a review, a check, a title fix, whatever.
