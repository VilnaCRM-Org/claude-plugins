---
tags: [trigger, capability, skill-parser-library-preference]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Writing a pre-merge script that verifies every service in `docker-compose.yml` sets a memory limit. I was going to use `sed` to cut out each service block. Good enough?
