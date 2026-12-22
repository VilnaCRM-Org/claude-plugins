---
tags: [outcome, capability, skill-api-platform-crud]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'API Platform is configured in YAML, never with PHP attributes (skills/api-platform-crud/SKILL.md, Constraints; implementing-ddd-architecture/REFERENCE.md contradicts it for DTOs).'
---
Add a `Coupon` resource (code, percent off, expiry date) to our Symfony + API Platform service with full create/read/update/delete over REST. The bounded context is `Billing`. Show me every file with its path and contents; don't write anything to disk.
