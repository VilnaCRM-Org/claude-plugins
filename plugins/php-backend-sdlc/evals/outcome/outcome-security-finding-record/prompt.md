---
tags: [outcome, capability, skill-security-audit]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'Finding records use the FINDING <family>-<n> schema with a regression_test field (skills/security-audit/SKILL.md, Format).'
---
I confirmed by hand that `GET /api/invoices/{id}` returns another tenant's invoice when I swap the id (handler at src/Billing/Application/Provider/InvoiceProvider.php:31). Write it up as a finding record in the format our security audits use, ready to hand to whoever fixes it.
