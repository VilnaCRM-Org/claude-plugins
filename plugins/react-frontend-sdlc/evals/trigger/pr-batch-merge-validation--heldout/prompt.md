---
tags: [trigger, capability, skill-pr-batch-merge-validation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
PR #201 merges cleanly with #202, and #202 merges cleanly with #203. So all three are safe together, right? Two of them edit the same Makefile.
