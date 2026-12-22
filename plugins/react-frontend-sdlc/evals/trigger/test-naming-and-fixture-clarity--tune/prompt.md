---
tags: [trigger, capability, skill-test-naming-and-fixture-clarity]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
This bats test is called "empty static dir" but the fixture copies 300 files into that directory and then deletes only the `.js` ones. I want to strip the fixture down. OK?
