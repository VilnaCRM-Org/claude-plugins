---
tags: [trigger, capability, skill-query-performance-analysis]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
GET /api/orders takes 4 seconds with 100 orders and the profiler shows 101 queries. Why, and how do I fix it?
