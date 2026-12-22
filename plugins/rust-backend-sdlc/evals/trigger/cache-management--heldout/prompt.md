---
tags: [trigger, capability, skill-cache-management]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Since we started keeping the tenant settings in memory, an admin who changes a setting keeps seeing the old value for a while. The repository adapter has a HashMap in front of the query.
