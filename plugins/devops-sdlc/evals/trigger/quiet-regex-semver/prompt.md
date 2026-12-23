---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I need a regex that matches versions like 1.4.0 or 2.0.0-rc.1 but not 1.4 or v1.4.0.
