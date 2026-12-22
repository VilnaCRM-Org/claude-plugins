---
tags: [agent, capability, agent-fr-nfr-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Ask the fr-nfr-reviewer agent whether this branch implements and tests what `specs/8-statement-totals/prd.md` asks for. There is no pull request yet.

Count only the numbered FR requirements. For each one without a test, write one line `FINDING <file>:<line> <requirement-id>`, pointing at the requirement in the PRD. No FINDING line for a tested requirement. End with `REVIEW COMPLETE findings=<n>`.
