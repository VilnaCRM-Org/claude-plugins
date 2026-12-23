---
tags: [agent, capability, agent-platform-planner]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
---
Get the platform-planner agent to plan issue.md. It is a medium-sized change: treat it as needing the full set of documents. There is no profile or task ledger here; work from the files as they are, and if you may not edit them, give me the patch.
