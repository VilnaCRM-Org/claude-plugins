---
tags: [agent, capability, agent-rust-implementer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---
Hand this story to the rust-implementer agent and show me its closing status block.

Story 1.2, overdue invoices: in `src/invoice.rs`, `Invoice` has a due time. Add `is_overdue` so the billing job can ask whether an invoice is past due at a given moment. An invoice is not overdue at the exact due time. Mode: serial, iteration 1/5.
