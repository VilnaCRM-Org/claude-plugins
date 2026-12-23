---
tags: [outcome, capability, skill-performance-budget-calibration]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/performance-budget-calibration/SKILL.md: set the budget to the heaviest audited URL plus roughly 30-35% headroom, in transfer bytes (273-284 KB here).'
---
I need a byte budget for scripts in our Lighthouse config. I measured every audited page on the production server; the heaviest transfers 210 KB of JavaScript (gzip). Give me the one number to assert and nothing I have to decide.
