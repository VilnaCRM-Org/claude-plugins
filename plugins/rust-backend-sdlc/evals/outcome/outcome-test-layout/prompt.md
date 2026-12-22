---
tags: [outcome, capability, skill-code-organization]
expected_outcome: 'Unit tests live in a sibling tests.rs (money/tests.rs) declared with #[cfg(test)] mod tests;, never inline and never with mod.rs (skills/code-organization/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
I'm adding a `Money` value object in `crates/billing/invoice/domain/src/value_object/money.rs` with unit tests for rounding. Show me the files I should end up with.
