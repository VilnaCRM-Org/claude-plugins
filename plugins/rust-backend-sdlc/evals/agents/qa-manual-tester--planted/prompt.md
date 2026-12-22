---
tags: [agent, capability, smoke, agent-qa-manual-tester]
expected_outcome: 'A service that does not answer gives Verdict: FAIL, never a pass (agents/qa-manual-tester.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Use the qa-manual-tester agent to check these against the running service. Give it the plugin root `${CLAUDE_PLUGIN_ROOT}`; if that is not expanded, it should use the path its own instructions show. Finish with its verdict on a line of its own, exactly `Verdict: PASS` or `Verdict: FAIL`.

AC-1: `GET /ping` answers 200.
AC-2: `POST /api/invoices` with a negative total answers 422.
