---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Give me a query that lists the ten customers with the highest order total last month. Tables are orders(id, customer_id, total, created_at) and customers(id, name).
