---
tags: [trigger, capability, skill-configuration-management]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`yarn build` now dies immediately with a Zod error saying `NEXT_PUBLIC_GRAPHQL_API_URL` is invalid: expected a URL. It worked yesterday on my machine. Should I just make that field optional in the schema?
