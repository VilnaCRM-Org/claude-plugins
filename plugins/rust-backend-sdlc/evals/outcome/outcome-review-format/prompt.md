---
tags: [outcome, capability, skill-code-review]
expected_outcome: 'A new #[allow] attribute is a Critical finding and the review ends with "## Verdict: FAIL" and a fenced json block of findings (skills/code-review/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Review this change to our service and give me your verdict.

```diff
--- a/crates/billing/invoice/application/src/totals.rs
+++ b/crates/billing/invoice/application/src/totals.rs
@@
+#[allow(clippy::indexing_slicing)]
+pub fn first_total(totals: &[i64]) -> i64 {
+    totals[0]
+}
```
