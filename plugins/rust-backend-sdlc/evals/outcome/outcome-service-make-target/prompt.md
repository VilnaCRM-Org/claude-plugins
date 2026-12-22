---
tags: [outcome, capability, skill-documentation-sync]
expected_outcome: 'A service-owned make target goes into make/service.mk and docs/make-targets-service.md, and its row into docs/make-targets-service.md (skills/documentation-sync/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Our service was generated from the company's Rust template, which gets re-synced now and then. I want a `make backfill-totals` target that runs our one-off job. Where should it go and what else do I update?
