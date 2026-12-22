---
tags: [trigger, capability, skill-uri-path-validation-normalization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
A CI gate confirms the service worker is included in coverage with `entry.endsWith('public/sw.js')`. Someone on the team says that's too loose. Is it?
