---
tags: [trigger, capability, skill-access-control-safety-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We added an ESLint selector that stops components from reading `user.roles` directly, and a small fixture file that does `roles.includes(ROLES.admin)` so CI proves the rule fires. Is that enough of a fixture? I want to be able to tell the security folks the ban is really enforced.
