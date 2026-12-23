---
tags: [trigger, capability, skill-playwright-mobile-device-lane]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I added a Pixel 7 project to `playwright.config.ts` and now the desktop screenshot specs also run on it, and the new touch specs run under Chrome, Firefox and Safari desktop too. Snapshot folders exploded.
