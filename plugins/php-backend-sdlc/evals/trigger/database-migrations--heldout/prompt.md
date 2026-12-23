---
tags: [trigger, capability, skill-database-migrations]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`doctrine:mongodb:schema:update` blows up after I renamed `state` to `status` on the order document, and old orders now come back with no status at all. What did I miss?
