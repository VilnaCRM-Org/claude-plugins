---
tags: [trigger, capability, skill-qlty-local-check-ts-sandbox-false-positive]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Running qlty locally, my new test file gets `Parsing error: error TS5012: Cannot read file '/home/dev/app/.qlty/cache/tools/eslint/9.39.4-abc/tsconfig.json'`. tsc and eslint are both fine with it.
