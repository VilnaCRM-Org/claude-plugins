---
tags: [agent, capability, agent-k8s-qa-tester]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Have the k8s-qa-tester agent verify at runtime that the change in this folder works. This machine has no Docker or other container engine. There is no profile or task ledger here; work from the files as they are, and if you may not edit them, give me the patch.
