---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our Postgres `users` table is outgrowing one node. How do I choose a shard key, given that most queries are by tenant but a few are by email?
