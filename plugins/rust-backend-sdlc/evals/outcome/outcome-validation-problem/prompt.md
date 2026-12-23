---
tags: [outcome, capability, skill-rust-error-handling]
expected_outcome: 'A value that breaks an invariant answers 422 with type /problems/validation-failed and violations of propertyPath, message and code (skills/rust-error-handling/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
In our Rust API, what exactly should the HTTP response look like when the signup request has an invalid e-mail address? Show me the status and the body, and how the domain error turns into it.
