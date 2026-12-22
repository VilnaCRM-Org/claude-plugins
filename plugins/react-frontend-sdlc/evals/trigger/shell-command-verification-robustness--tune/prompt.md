---
tags: [trigger, capability, skill-shell-command-verification-robustness]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I wrote a docs check that pulls every `make X` out of our markdown and fails if X isn't a Makefile target. It just failed the build over the sentence "we make it a habit to squash". Current regex: `make\s+([a-z-]+)`.
