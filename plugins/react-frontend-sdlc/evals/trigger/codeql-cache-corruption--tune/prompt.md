---
tags: [trigger, capability, skill-codeql-cache-corruption]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The security workflow is red on my branch only:

```text
Invalid checksum for page 14 of the compressed relation locations_default. The database is corrupt and should be re-created
```

I re-ran it three times. main is green. What now?
