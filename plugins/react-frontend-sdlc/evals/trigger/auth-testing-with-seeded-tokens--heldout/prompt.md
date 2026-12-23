---
tags: [trigger, capability, skill-auth-testing-with-seeded-tokens]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Acceptance criterion says: "a first-time visitor who follows a deep link lands on it after signing in". In the e2e environment there is no such thing as a first-time visitor, the session is always pre-seeded. Clearing localStorage in the spec made it flaky. What's the right test plan?
