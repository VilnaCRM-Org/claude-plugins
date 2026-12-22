---
tags: [trigger, capability, skill-test-discovery-contract]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Can you write a bats test that fails if any spec file in our repo isn't picked up by Jest or Playwright? We've been bitten twice by files that silently never ran.
