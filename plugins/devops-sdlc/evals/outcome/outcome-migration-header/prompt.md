---
tags: [outcome, capability, skill-zero-downtime-database]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/zero-downtime-database/SKILL.md: a migration starts with `-- phase: expand|migrate|contract` and `-- release: <int>`, and sets `SET LOCAL lock_timeout`.'
---
Write the SQL migration file that adds a nullable `locale` column to `accounts`. It ships with release 42. Show me the whole file.
