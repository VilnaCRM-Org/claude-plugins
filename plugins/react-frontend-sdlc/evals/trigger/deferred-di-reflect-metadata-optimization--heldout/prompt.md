---
tags: [trigger, capability, skill-deferred-di-reflect-metadata-optimization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`src/index.tsx` starts with `import 'reflect-metadata';` and so does our DI config file, which we only pull in on the first form submit. Is the first one needed?
