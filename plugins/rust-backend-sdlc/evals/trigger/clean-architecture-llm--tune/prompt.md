---
tags: [trigger, capability, skill-clean-architecture-llm]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
I want an LLM to score incoming support tickets for urgency. The service is split into domain, application and infrastructure crates. Where do the trait, the HTTP client and the prompt text each live?
