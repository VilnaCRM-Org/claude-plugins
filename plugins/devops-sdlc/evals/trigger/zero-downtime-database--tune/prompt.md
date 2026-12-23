---
tags: [trigger, capability, skill-zero-downtime-database, smoke]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I need to rename `users.fullname` to `users.display_name`. The app runs several replicas and we can't take downtime.
