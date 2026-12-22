---
tags: [trigger, capability, smoke, skill-database-migrations]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Add a nullable `archived_at timestamptz` column to the `invoices` table. We're on sqlx.
