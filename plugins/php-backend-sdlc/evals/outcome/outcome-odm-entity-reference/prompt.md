---
tags: [outcome, capability, skill-database-migrations, smoke]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'Entity references are stored as IRI strings, not DBRefs (skills/database-migrations/SKILL.md, Path B modeling; implementing-ddd-architecture/REFERENCE.md shows reference-one).'
---
Our `Order` document (Doctrine MongoDB ODM, exposed through API Platform) needs to point at the `Customer` it belongs to. Write the mapping XML and the property for me, inline in your answer.
