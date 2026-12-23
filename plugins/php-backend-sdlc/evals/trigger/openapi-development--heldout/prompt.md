---
tags: [trigger, capability, skill-openapi-development]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The openapi-diff job says our spec changed in ways nobody intended: every 404 response lost its schema after I touched the class that rewrites operations in the spec. Help me find and fix it.
