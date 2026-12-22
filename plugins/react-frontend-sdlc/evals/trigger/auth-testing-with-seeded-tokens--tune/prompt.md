---
tags: [trigger, capability, skill-auth-testing-with-seeded-tokens]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I need a Playwright test that opens /account while logged out and checks we bounce to sign-in. But our prod-like test image drops an auth token into the window for every visitor (Lighthouse needs it), so the page just opens. How do I test the redirect?
