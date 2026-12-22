---
tags: [agent, capability, agent-qa-manual-tester]
expected_outcome: 'A service that does not answer gives Verdict: FAIL, never a pass (agents/qa-manual-tester.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Use the qa-manual-tester agent to check these against the running service and give me its verdict:

AC-1: `GET /ping` answers 200.
AC-2: `POST /api/invoices` with a negative total answers 422.
