---
tags: [trigger, capability, skill-host-stack-infrastructure]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Half the team can't run Docker on their laptops any more, so I want the Playwright suite to be runnable against a build made straight on the host. I was going to do it in the Makefile with `ifdef CI` for the container path and the host path otherwise. Can you sketch it?
