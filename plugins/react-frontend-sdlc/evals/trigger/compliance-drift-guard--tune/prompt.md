---
tags: [trigger, capability, skill-compliance-drift-guard]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We keep a markdown table that says where each UI component came from and which accessibility rules it deliberately deviates from. It's already wrong in places: two rows point to deleted files. How do we make CI catch that?
