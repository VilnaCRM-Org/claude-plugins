---
tags: [outcome, capability, skill-clean-architecture-llm]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'No new Port/ directory without approval; the interface goes into a class-type directory (skills/clean-architecture-llm/SKILL.md, step 2).'
---
I'm adding an AI step to the `Catalog` context that suggests a category for a new product. I want the model behind an interface so tests don't call it. List the exact path under src/ for the interface, the adapter and the prompt builder. Don't create the files.
