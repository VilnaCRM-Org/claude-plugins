---
tags: [trigger, capability, skill-test-naming-and-fixture-clarity]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Review comment on my Jest spec: "the name says `renders without user` but your setup passes a user with no avatar". How should I rename it, and do I need to say why the fixture has those extra fields?
