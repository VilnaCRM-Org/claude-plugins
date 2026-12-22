---
tags: [trigger, capability, skill-zero-downtime-database]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Building an index on the events table locked writes for 4 minutes last time. How should this migration file look?

```sql
BEGIN;
CREATE INDEX idx_events_account ON events(account_id);
COMMIT;
```
