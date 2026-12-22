---
tags: [outcome, capability, skill-cache-management]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'Caching lives in a Cached{Entity}Repository decorator and is invalidated by domain event subscribers (skills/cache-management/SKILL.md, Critical cache policy).'
---
`ProductRepository::findById` is our hottest query. Add Redis caching for it, and make sure a price change is visible soon after it is saved. We publish a `ProductPriceChanged` domain event already. Show the code here, no need to edit files.
