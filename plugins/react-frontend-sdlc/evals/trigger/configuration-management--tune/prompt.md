---
tags: [trigger, capability, skill-configuration-management]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
---
Add an env var for the analytics endpoint and use it in the header component. I was going to write `process.env.REACT_APP_ANALYTICS_URL` right in the component.
