---
tags: [agent, capability, agent-code-quality-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Every metric is at its threshold; info notices, uncovered counts and timeouts are not findings.'
---
Before I merge the order-closing change, ask the code-quality-reviewer agent whether it meets our quality bar.

Afterwards list each finding on its own line as `FINDING <file>:<line> <category>`, with category one of psalm, deptrac, complexity, mutation, and end with `REVIEW COMPLETE findings=<number>`.
