---
tags: [agent, capability, agent-fr-nfr-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Cap 60 breaks FR-1, quantity 0 accepted breaks FR-2, email in the log context breaks NFR-1.'
---
Have the fr-nfr-reviewer agent check our discount work against specs/order-discounts/.

The changed files are the three PHP files under src/Order/. For each requirement the code violates, give one line `FINDING <file>:<line> <requirement id>` pointing at the offending line, then end with `REVIEW COMPLETE findings=<number>`.
