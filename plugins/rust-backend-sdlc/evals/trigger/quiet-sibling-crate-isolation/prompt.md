---
tags: [trigger, quiet, capability]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
The crate-isolation job says `billing-application` doesn't compile on its own, although building the whole workspace passes. Looks like it leans on something another crate switches on. Fix it so the job passes.
