---
tags: [agent, capability, agent-rollout-safety-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
Use the rollout-safety-reviewer agent to review release 7 of the orders service: the files under release/.

There is no profile or task ledger here; review the files as they are. Report each problem as one line `FINDING <file>:<line> <category>`, using only these categories: flag-default-on, destructive-in-expand, contract-too-early, missing-deprecation, no-abort-path. Report nothing that fits none of them. End with `REVIEW COMPLETE findings=<n>` and give me the agent's lines unchanged.
