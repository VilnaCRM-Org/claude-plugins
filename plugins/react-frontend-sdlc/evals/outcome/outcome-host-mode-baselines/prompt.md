---
tags: [outcome, capability, skill-host-stack-infrastructure]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/host-stack-infrastructure/SKILL.md: baseline-writing targets stay unavailable in the alternate mode and exit with an explanatory error.'
---
`HOST_STACK=1 make test-visual` now works without Docker. Do the same for the screenshot update target so people can re-record baselines on their laptops:

```make
test-visual-update: start-prod
    $(PLAYWRIGHT) test tests/visual --update-snapshots
```
