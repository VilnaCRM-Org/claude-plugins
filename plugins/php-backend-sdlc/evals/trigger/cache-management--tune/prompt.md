---
tags: [trigger, capability, skill-cache-management, smoke]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
GET /api/products/{id} hits Mongo about 400 times a second and the product almost never changes. I want to keep it in Redis without serving old prices for long after an edit. What's the right way to do it here?
