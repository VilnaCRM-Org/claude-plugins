---
tags: [trigger, capability, skill-observability-instrumentation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Finance asked how many refunds we issue per day and for how much. We already raise a `RefundIssued` domain event. How should we record this?
