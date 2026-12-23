---
tags: [trigger, capability, skill-cache-management]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
`GET /api/countries` hits Postgres about 900 times a second for data that changes maybe once a month. Product says five minutes stale is fine. Add something so we stop hammering the database.
