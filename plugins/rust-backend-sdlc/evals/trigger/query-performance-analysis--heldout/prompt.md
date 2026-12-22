---
tags: [trigger, capability, skill-query-performance-analysis]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Our request log shows 201 SQL statements for one call to `GET /api/projects`, one for the list and then one per project for its owner.
