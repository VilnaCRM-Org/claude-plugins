---
tags: [trigger, capability, skill-uri-path-validation-normalization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our CloudFront function only serves known asset extensions from `/images/`: it checks `uri.endsWith('.png') || uri.endsWith('.js')`. A pentester fetched `/images/%2Eenv.js`. How?
