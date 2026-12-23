---
tags: [trigger, capability, skill-cache-management]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Since last week's release people update their shipping address and the old one keeps showing for ten minutes. We added `$cache->get()` inside the address repository with a TTL and nothing else. Please help me fix this properly.
