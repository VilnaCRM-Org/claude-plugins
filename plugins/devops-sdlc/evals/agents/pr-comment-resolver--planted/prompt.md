---
tags: [agent, capability, agent-pr-comment-resolver, smoke]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
---
review-threads.md holds the open review threads on my pull request. Have the pr-comment-resolver agent go through them. There is no profile or task ledger here; work from the files as they are, and if you may not edit them, give me the patch.
