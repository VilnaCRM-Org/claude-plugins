---
tags: [trigger, capability, skill-api-platform-crud]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The frontend team complains that PATCH /api/warehouses/{id} rejects a body with only `capacity` in it and answers that `name` should not be blank. We use one input class for POST, PUT and PATCH. How do I sort this out?
