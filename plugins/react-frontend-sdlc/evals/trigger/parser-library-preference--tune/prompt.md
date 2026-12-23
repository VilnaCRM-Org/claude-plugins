---
tags: [trigger, capability, skill-parser-library-preference]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Third patch in a month to the same shell check: it reads our workflow YAML with `grep -E '^\s+node-version:'` and now someone wrote the key in quotes, so it passed while pinning nothing. What regex handles that?
