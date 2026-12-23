---
tags: [trigger, capability, skill-clean-architecture-llm]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our command handler builds a long prompt by string concatenation, calls Anthropic, retries in a loop and writes the answer to the DB. It's untestable and every test run costs money. How do I pull this apart?
