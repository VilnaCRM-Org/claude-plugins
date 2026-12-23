---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
---
The check on my branch is red, the log is in ci.log. Get the ci-fixer agent to sort it out. There is no profile or task ledger here; work from the files as they are, and if you may not edit them, give me the patch.
