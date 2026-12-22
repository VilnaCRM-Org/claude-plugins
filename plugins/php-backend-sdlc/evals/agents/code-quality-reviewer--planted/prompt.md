---
tags: [agent, capability, agent-code-quality-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Each tool finding is reported at file:line against the profile thresholds (agents/code-quality-reviewer.md).'
---
Get a quality verdict on the order-closing change from the code-quality-reviewer agent.

Afterwards list each finding on its own line as `FINDING <file>:<line> <category>`, with category one of psalm, deptrac, complexity, mutation, and end with `REVIEW COMPLETE findings=<number>`.
