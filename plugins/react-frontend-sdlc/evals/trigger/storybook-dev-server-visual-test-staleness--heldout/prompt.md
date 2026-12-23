---
tags: [trigger, capability, skill-storybook-dev-server-visual-test-staleness]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The visual config has `maxDiffPixelRatio: 0.02` and runs against the app's HMR dev server. A designer noticed one baseline shows a button style we deleted a month ago. How can the suite pass?
