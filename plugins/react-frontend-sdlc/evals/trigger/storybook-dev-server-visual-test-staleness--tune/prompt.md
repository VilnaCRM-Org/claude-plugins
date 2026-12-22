---
tags: [trigger, capability, skill-storybook-dev-server-visual-test-staleness]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our committed screenshot for the login card still shows the English copy from before we switched to Ukrainian, and the visual job is green. `--update-snapshots` doesn't rewrite it. Playwright points at `storybook dev`.
