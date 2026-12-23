---
tags: [trigger, capability, skill-deferred-di-reflect-metadata-optimization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The bundle report shows reflect-metadata in the initial chunk, although we load the tsyringe container lazily with `await import()`. Can we get it out of there?
