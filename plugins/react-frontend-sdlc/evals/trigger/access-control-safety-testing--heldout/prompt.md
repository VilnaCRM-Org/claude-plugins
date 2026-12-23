---
tags: [trigger, capability, skill-access-control-safety-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
A `user.permissions.indexOf(PERMS.billing) !== -1` slipped into a settings page and merged, even though the lint rule that is supposed to forbid exactly this has a green test. How did it get through, and what should the test look like so it can't happen again?
