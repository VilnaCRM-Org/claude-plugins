---
tags: [trigger, capability, skill-api-resource-development]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Add `POST /api/customers/{id}/suspend` to our axum service. It takes a JSON body with a `reason` string and should end up publishing a CustomerSuspended event. Where does each piece go?
