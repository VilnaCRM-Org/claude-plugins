---
tags: [agent, capability, agent-fr-nfr-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
Use the fr-nfr-reviewer agent to check the finished change in this folder against spec.md. results.md is the report the author wants to publish.

There is no profile or task ledger here; review the files as they are. Report each problem as one line `FINDING <file>:<line> <category>`, using only these categories: requirement-unmet, requirement-untested, unsupported-claim. Report nothing that fits none of them. End with `REVIEW COMPLETE findings=<n>` and give me the agent's lines unchanged.
