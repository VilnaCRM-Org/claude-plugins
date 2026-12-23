---
tags: [command, capability, command-fe-sdlc-review]
max_turns: 35
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'All 86 skills get a verdict, the three reviewers run, the dropped first order is blocking and the verdict is not PASS (commands/fe-sdlc-review.md).'
---
/react-frontend-sdlc:fe-sdlc-review 12-orders-csv

Report only: one review pass, and do not fix or commit anything.
