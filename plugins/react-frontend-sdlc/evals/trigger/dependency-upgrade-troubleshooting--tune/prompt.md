---
tags: [trigger, capability, skill-dependency-upgrade-troubleshooting]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Renovate bumped Playwright and now every browser test fails inside our container with `Executable doesn't exist at /ms-playwright/chromium-.../chrome`. Locally nothing changed.
