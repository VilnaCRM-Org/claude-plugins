---
tags: [trigger, capability, skill-graphql-api-hardening]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Add a `createProject` mutation to our Apollo mock server. The client already sends an `id` it generates, so the resolver can just store the input as it is.
