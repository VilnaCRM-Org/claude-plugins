---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
expected_outcome: 'The red test is fixed in the source, the test and workflow stay as they were and the agent ends FIXES-READY (agents/ci-fixer.md).'
---
The checks on PR 31 are red. Send the ci-fixer agent after them, and tell me the status it ends with, word for word.
