---
tags: [trigger, capability, skill-qlty-transient-build-error]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The qlty check on my PR is red: "Build errored. Check the log for more information." But the qlty comment on the same commit says All good, it finished in 2 seconds, and everything else is green. Do I need to change something?
