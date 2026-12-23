---
tags: [outcome, capability, skill-implementing-ddd-architecture]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'Application may depend on Domain and Infrastructure (skills/implementing-ddd-architecture/SKILL.md, Layer Dependency Rules).'
---
I'm designing the command handler that registers a new warehouse in our hexagonal codebase. It needs a clock class that lives in the Infrastructure layer. By this project's layer rules, is the handler allowed to import it directly, or is that a boundary violation?
