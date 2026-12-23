---
tags: [trigger, capability, skill-observability-instrumentation]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
When a payment fails in production we can't tell which request it was. Make the handler and the adapter log enough to follow one request through.
