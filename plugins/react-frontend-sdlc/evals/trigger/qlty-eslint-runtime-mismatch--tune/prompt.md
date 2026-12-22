---
tags: [trigger, capability, skill-qlty-eslint-runtime-mismatch]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Qlty says "Build errored. Check the log for more information." and the cloud log ends with:

```text
ESLint: 10.0.1
TypeError: Error while loading rule 'react/display-name': contextOrFilename.getFilename is not a function
```

Local `qlty check` is green. Lockfile has eslint 9.
