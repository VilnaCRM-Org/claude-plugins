---
tags: [trigger, capability, skill-github-actions-workflow-authoring]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The bundle-size check is required on main. A PR that bumped our Dockerfile's Node version shows it green, but the run has no jobs. The workflow has `paths: ['src/**']`.
