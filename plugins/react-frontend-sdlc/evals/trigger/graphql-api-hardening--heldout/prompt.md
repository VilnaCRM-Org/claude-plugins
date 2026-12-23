---
tags: [trigger, capability, skill-graphql-api-hardening]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our mock GraphQL server returns `error.message` and the stack in `extensions` so we can debug the frontend. A pentest note says this is unacceptable. Rework the error formatter.
