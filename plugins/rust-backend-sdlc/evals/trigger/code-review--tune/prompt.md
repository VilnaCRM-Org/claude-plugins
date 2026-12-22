---
tags: [trigger, capability, skill-code-review]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Review my branch against origin/main and give me the findings in a form our tooling can parse, with a pass or fail at the end.
