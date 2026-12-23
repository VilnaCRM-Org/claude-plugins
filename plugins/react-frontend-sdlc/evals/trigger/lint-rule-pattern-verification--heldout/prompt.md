---
tags: [trigger, capability, skill-lint-rule-pattern-verification]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I added this esquery selector to stop people reading env vars directly: `MemberExpression[object.name='process'][property.name='env']`. It has never fired, and I'm not sure it even can. How do I make sure it catches every way of writing that?
