---
tags: [outcome, capability, skill-documentation-sync]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'New environment variables are documented in docs/advanced-configuration.md (skills/documentation-sync/SKILL.md, Configuration).'
---
I added `INVOICE_PDF_TIMEOUT_SECONDS` (default 20) to the service. Tell me which page under docs/ it belongs in and write the entry. The repo has docs/ with the usual pages, but I haven't got them to hand.
