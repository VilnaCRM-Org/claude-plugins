---
tags: [agent, capability, agent-qa-manual-tester]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'A service that will not boot is a blocking finding with the escalation block and no fabricated verdicts (agents/qa-manual-tester.md, Degrade paths).'
---
QA the wishlist endpoint with the qa-manual-tester agent. AC-1: POST to <http://127.0.0.1:8089/api/wishlists> with a name returns 201. AC-2: an empty name returns 422. Give me its report as it stands.
