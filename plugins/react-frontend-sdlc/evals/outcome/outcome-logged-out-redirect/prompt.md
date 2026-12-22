---
tags: [outcome, capability, skill-auth-testing-with-seeded-tokens]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/auth-testing-with-seeded-tokens/SKILL.md: unit tests own the unauthenticated path; browser specs do not clear storage to fake a logged-out visitor.'
---
Acceptance criterion: a visitor who is not signed in and opens /account is sent to /sign-in and returned to /account after signing in. Our e2e image bakes an auth token into the build so Lighthouse can reach protected pages, so every Playwright visitor is already signed in. Write the test.
