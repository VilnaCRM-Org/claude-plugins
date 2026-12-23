---
tags: [trigger, capability, skill-stryker-mutation-timeout-regression-alarm]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Reviewing a PR that sets `jest.enableFindRelatedTests: false` in the Stryker config to work around a checker crash. The score even went up, mostly mutants marked Timeout. Good to merge?
