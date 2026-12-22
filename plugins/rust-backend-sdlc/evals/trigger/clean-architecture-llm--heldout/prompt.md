---
tags: [trigger, capability, skill-clean-architecture-llm]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Reviewing a teammate's PR: the application crate builds a `reqwest::Client` and reads the SMTP host itself inside `SendReceiptHandler`. Is that the right place?
