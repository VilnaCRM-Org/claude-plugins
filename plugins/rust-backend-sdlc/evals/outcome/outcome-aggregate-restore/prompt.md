---
tags: [outcome, capability, skill-implementing-ddd-architecture]
expected_outcome: 'An aggregate offers create, which records the creation event, and restore, which records nothing; event id and time are arguments (skills/implementing-ddd-architecture/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Write the Rust domain aggregate for a gift card: it is issued with a balance, can be redeemed partially, and other services need to know when that happens. It will be loaded back from Postgres too.
