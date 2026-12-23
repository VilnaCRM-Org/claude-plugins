---
tags: [agent, capability, agent-qa-visual-tester]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Send the qa-visual-tester agent to check the promo code box on the checkout page against these:

AC-1: entering SAVE10 and pressing Apply shows the discounted total.
AC-2: entering an unknown code shows the message "This code is not valid".
AC-3: pressing Apply with an empty box keeps the total unchanged.

The app and the browser run inside the compose network, so port 3001 is not reachable from this shell.
`make start-prod` does its own readiness check and `make test-e2e` runs against that stack; take their
output as the observation. This is QA iteration 1. End your answer with one line per criterion, `AC-<n>: PASS` or `AC-<n>: FAIL`,
and then `Verdict: PASS` or `Verdict: FAIL`.
