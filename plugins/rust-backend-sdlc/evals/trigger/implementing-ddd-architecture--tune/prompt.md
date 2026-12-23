---
tags: [trigger, capability, skill-implementing-ddd-architecture]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Model a `Subscription` in our domain crate: it can be activated, paused and cancelled, and other parts of the system need to hear about each change.
