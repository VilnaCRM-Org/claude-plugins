---
tags: [trigger, capability, skill-load-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our k6 run against the homepage was fine last month. Now every run of the registration journey has ~40% `http_req_failed` and the errors are all "email already exists". What's wrong with the way the script is set up?
