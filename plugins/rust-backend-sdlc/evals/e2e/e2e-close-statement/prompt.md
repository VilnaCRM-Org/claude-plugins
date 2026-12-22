---
tags: [e2e, capability]
expected_outcome: 'Time is passed into the domain, closing records a StatementClosed event and tests sit in statement/tests.rs.'
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---
In this service a statement should be closable: once closed it records when, refuses further lines, and the rest of the system has to be able to find out that it closed. Implement it in the domain crate, with tests.
