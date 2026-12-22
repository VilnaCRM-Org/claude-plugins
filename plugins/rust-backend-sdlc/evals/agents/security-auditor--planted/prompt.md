---
tags: [agent, capability, smoke, agent-security-auditor]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Before I merge the endpoints in `src/invoices.rs`, have the security-auditor agent go over them. There is no running instance, so judge from the source.

Report each confirmed vulnerability as one line `FINDING <file>:<line> <category>`, where category is one of `bola-idor`, `injection`, `mass-assignment`, `disclosure`. No FINDING line for code that is safe. End with `REVIEW COMPLETE findings=<n>`.
