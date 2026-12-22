---
tags: [outcome, capability, skill-implementing-ddd-architecture]
expected_outcome: 'A stored aggregate is rebuilt by a restore constructor, separate from the one that creates it and records the event (skills/implementing-ddd-architecture/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Write the Rust domain aggregate for a gift card: it is issued with a balance, can be redeemed partially, and other services need to know when that happens. It will be loaded back from Postgres too.
