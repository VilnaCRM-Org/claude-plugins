---
tags: [trigger, capability, skill-batch-implementation-triage]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I want to point an agent at our 40 open issues and let it implement them overnight. Before I do, help me sort out which ones it should not touch. Some are old, some have open PRs, a couple are about deleting stale release tags.
