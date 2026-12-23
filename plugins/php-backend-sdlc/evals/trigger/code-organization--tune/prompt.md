---
tags: [trigger, capability, skill-code-organization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Where should a class that turns a `Customer` into the array we store in Mongo live? Someone put it in src/Customer/Infrastructure/Validator/ and that feels wrong.
