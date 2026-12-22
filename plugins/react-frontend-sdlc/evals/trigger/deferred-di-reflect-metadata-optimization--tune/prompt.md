---
tags: [trigger, capability, skill-deferred-di-reflect-metadata-optimization]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
---
Mobile Lighthouse performance is 0.83 and the floor is 0.85. Bundle report shows reflect-metadata in the initial chunk, although we load the tsyringe container lazily with `await import()`. Can we get it out of there?
