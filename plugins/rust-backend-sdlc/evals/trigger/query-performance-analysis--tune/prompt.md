---
tags: [trigger, capability, skill-query-performance-analysis]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
`SELECT * FROM orders WHERE customer_id = $1 ORDER BY created_at DESC OFFSET 40000 LIMIT 20` takes 1.8 s in prod. Make it fast.
