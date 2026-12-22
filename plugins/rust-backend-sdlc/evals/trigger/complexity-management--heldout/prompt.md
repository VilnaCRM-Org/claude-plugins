---
tags: [trigger, capability, skill-complexity-management]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
`this function has too many arguments (8/5)` on our `create_shipment` helper. The quickest thing would be to bump the limit in clippy.toml, right?
