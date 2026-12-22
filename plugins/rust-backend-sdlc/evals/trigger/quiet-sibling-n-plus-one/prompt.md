---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
The team page is slow: we load the members and then query each member's role separately. Should I put a cache in front of it?
