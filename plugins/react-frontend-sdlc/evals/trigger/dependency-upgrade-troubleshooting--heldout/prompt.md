---
tags: [trigger, capability, skill-dependency-upgrade-troubleshooting]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
After upgrading Playwright, about sixty screenshot tests fail on webkit only, each differing by a pixel here and there. Nothing in the UI changed. Do I raise maxDiffPixelRatio?
