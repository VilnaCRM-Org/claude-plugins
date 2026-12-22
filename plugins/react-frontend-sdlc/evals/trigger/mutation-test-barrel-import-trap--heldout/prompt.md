---
tags: [trigger, capability, skill-mutation-test-barrel-import-trap]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our Stryker run went from 20 minutes to over three hours after a refactor that "tidied imports" so that services and hooks pull everything from the top-level components index. Is that related?
