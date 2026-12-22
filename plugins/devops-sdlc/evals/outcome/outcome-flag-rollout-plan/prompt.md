---
tags: [outcome, capability, skill-feature-flags, smoke]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/feature-flags/SKILL.md and contract/platform-contract.yml: key <service>.<feature>; ladder qa-cohort, 1, 5, 25, 50-ab, 100; every step after qa-cohort needs `Soak note: <text>` in the PR body.'
---
We're adding an export button to the invoices service and want to release it gradually. Give me the flag name, the exposure steps in order, and what each promotion pull request has to say.
