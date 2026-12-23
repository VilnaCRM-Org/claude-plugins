---
tags: [trigger, capability, skill-implementing-ddd-architecture]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
My `Subscription` class is all getters and setters, and every rule about when it can be cancelled sits in three different handlers. I'd like to do this properly.
