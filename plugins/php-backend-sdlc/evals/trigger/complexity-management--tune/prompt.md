---
tags: [trigger, capability, skill-complexity-management]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
PHPInsights fails the build: complexity 91.8, and it points at `PriceCalculator::calculate` which is a wall of nested ifs for customer type, country and coupon. Help me get it through.
