---
tags: [trigger, capability, skill-frontend-testing-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our Jest tests fail randomly because each one makes up its own user data and some assertions call faker twice expecting the same value. How should test data be set up here?
