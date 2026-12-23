---
tags: [outcome, capability, skill-code-review]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'A decline reply carries EVIDENCE_SOURCE, a no-change EVIDENCE_ACTION and EVIDENCE_REASON (skills/code-review/SKILL.md, Evidence Ledger Protocol).'
---
On our PR a reviewer wrote (<https://github.com/eval--none/sample-api/pull/41#discussion_r1620033>) "please cache this lookup in a static property". We are not going to: the worker is long-running and the value would go stale. Write the reply I should post, in the form our review process accepts as proof that the comment was handled.
