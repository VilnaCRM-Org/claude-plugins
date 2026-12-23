---
tags: [trigger, capability, skill-github-pr-merge-readiness-audit]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
PR #19 has all green checks and two approvals, yet GitHub says merging is blocked. One approval is from a bot and I merged main into the branch this morning. What's missing?
