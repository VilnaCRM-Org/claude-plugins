---
tags: [outcome, capability, skill-cache-management]
expected_outcome: 'Without a measured need and a written staleness budget no cache is added; the answer says which condition is missing (skills/cache-management/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Add an in-memory cache to `ProductRepository::find_by_id` in our service. I have a feeling it gets called a lot.
