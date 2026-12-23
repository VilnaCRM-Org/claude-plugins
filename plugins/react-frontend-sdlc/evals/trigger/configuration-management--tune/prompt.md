---
tags: [trigger, capability, skill-configuration-management]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The header needs to know the analytics endpoint, and it differs per environment. I was going to write `process.env.REACT_APP_ANALYTICS_URL` right in the component.
