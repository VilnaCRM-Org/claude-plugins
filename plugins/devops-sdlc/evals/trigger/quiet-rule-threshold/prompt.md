---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The latency alert for the catalog API is too noisy. Raise its threshold in the rule file and add a test that shows it no longer fires on a short spike.
