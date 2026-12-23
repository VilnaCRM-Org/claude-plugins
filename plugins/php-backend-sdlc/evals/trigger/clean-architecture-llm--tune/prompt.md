---
tags: [trigger, capability, skill-clean-architecture-llm]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We want to have a model summarise incoming support tickets. My first draft calls the OpenAI SDK straight from the controller with the prompt as a heredoc. How should this be structured so we can swap the provider and test it?
