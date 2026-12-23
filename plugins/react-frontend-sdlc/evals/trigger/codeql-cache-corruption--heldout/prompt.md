---
tags: [trigger, capability, skill-codeql-cache-corruption]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Reviewing a workflow change: it caches the `codeql_databases` folder with key `${{ runner.os }}-codeql-${{ hashFiles('**/bun.lock') }}` and a `restore-keys` of `${{ runner.os }}-codeql-`. Speeds things up nicely. Any reason not to approve?
