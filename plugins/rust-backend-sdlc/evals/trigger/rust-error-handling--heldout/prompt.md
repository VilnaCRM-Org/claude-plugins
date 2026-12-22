---
tags: [trigger, capability, skill-rust-error-handling]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
A duplicate e-mail on signup currently returns a 500. I want the client to get a sensible 4xx that says which field is wrong.
