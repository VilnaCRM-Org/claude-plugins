---
tags: [trigger, capability, skill-edge-gateway]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
A legit POST with some HTML in the body gets a 403 from the WAF at the gateway. How do I let just that route through without switching the protection off?
