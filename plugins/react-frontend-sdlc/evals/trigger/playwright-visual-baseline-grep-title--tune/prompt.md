---
tags: [trigger, capability, skill-playwright-visual-baseline-grep-title]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I ran `playwright test tests/visual --update-snapshots -g figma-parity`, it exited 0, and there is no new PNG anywhere. The test is titled "Card - Figma parity".
