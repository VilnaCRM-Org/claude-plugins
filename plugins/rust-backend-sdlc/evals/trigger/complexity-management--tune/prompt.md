---
tags: [trigger, capability, skill-complexity-management]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Clippy fails the build: `the function has a cognitive complexity of (14/8)` on `apply_discounts`. It's a pile of nested ifs over customer tier, coupon and country.
