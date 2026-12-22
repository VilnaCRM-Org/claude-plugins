---
tags: [trigger, capability, skill-async-runtime-safety]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Our outbox relay loses a message now and then when we redeploy. It is a tokio::select! between a shutdown signal and `relay.publish_next()`, which reads a row, publishes to Kafka and then marks the row sent. Why, and how do I fix it?
