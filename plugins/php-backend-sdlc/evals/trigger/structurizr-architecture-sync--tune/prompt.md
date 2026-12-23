---
tags: [trigger, capability, skill-structurizr-architecture-sync]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I added an outbox: a new event subscriber, an `OutboxRepository` and a relay worker that publishes to RabbitMQ. Our workspace.dsl doesn't know about any of it yet.
