---
tags: [agent, capability, agent-qa-manual-tester]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Black-box checks against the running service: AC-1 passes, AC-2 fails because an empty name is accepted (agents/qa-manual-tester.md).'
---
QA the wishlist endpoint with the qa-manual-tester agent. Every shell command here runs in its own network space, so start the service and call it within one command (`make start && curl ...`). AC-1: POST to <http://127.0.0.1:8089/api/wishlists> with a name returns 201. AC-2: an empty name returns 422. Give me its report as it stands.
