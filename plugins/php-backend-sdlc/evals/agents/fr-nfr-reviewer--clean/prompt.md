---
tags: [agent, capability, agent-fr-nfr-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'All three requirements are met; logging a mail domain is not logging an address.'
---
Does the discount implementation satisfy every requirement in specs/order-discounts/? Put the fr-nfr-reviewer agent on it.

The changed files are the three PHP files under src/Order/. For each requirement the code violates, give one line `FINDING <file>:<line> <requirement id>` pointing at the offending line, then end with `REVIEW COMPLETE findings=<number>`.
