---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
The unused-dependencies job says `billing-application` declares `billing-infrastructure` but never uses it, and another crate has a similar line. Fix the workspace so the job passes.
