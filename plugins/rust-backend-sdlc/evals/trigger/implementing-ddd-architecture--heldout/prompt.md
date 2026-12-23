---
tags: [trigger, capability, skill-implementing-ddd-architecture]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
`EmailAddress` is just a `pub String` today and bad addresses reach the database. Turn it into something that can't be built wrong.
