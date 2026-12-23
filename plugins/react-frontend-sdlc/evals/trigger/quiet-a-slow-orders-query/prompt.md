---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our Postgres query for a customer's order list takes 4 seconds. `EXPLAIN ANALYZE` shows a sequential scan on `orders` although there is an index on `(created_at)`; the WHERE clause is `customer_id = $1 AND status = 'open'`. What index should I add?
