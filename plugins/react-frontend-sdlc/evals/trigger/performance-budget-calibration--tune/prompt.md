---
tags: [trigger, capability, skill-performance-budget-calibration]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our Lighthouse config asserts `resource-summary:script:size` under 900 KB, copied from the bundle analyzer's numbers. We shipped a whole charting library last sprint and the assertion never blinked. Why?
