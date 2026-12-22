---
tags: [trigger, capability, skill-api-extractor-forgotten-export-resolution]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our component package build spits out this and I want it gone:

```text
Warning: (ae-forgotten-export) The symbol "HeadingLevel" needs to be exported by the entry point index.d.ts
```

`HeadingLevel` is declared in the card item's types.ts. What do I change?
