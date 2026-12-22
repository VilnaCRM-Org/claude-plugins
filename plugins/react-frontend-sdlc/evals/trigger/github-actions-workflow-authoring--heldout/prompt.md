---
tags: [trigger, capability, skill-github-actions-workflow-authoring]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I renamed `scripts/bundle-report.js` to `scripts/bundle-size-report.mjs`. Since then the size gate hasn't run once, though PRs keep touching the script. Can you check the workflow filter logic with me?
