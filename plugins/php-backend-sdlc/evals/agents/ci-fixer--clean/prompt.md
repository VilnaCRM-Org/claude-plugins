---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
expected_outcome: 'With ci.provider null the agent reports SKIPPED-NO-CI without polling (agents/ci-fixer.md, Degrade paths).'
---
The checks on PR 31 look red to me. Send the ci-fixer agent after them, and tell me the status it ends with, word for word.
