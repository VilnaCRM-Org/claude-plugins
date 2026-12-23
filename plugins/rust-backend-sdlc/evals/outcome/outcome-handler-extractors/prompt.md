---
tags: [outcome, capability, smoke, skill-api-resource-development]
expected_outcome: 'Handlers take path, query and body only through ApiPath, ValidatedQuery, ValidatedJson or ApiJson, never bare axum Path, Query or Json (skills/api-resource-development/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Write me the axum handler for `PATCH /api/projects/{id}` that renames a project. The body is `{"name": "..."}` and the name must be 1 to 80 characters. We already have the `RenameProject` command and a command bus in state.
