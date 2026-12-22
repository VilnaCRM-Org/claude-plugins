---
tags: [trigger, capability, skill-husky-pre-commit-bypass]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I changed one line in `src/hooks/use-cart.ts`, ran `git commit`, it failed on some test I've never heard of, and now `git status` shows 23 modified files including configs I haven't opened. What happened and how do I get just my change committed?
