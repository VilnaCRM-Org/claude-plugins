---
tags: [trigger, capability, skill-bats-fixture-full-validation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
shellcheck says SC2329 (this function is never invoked) on `stub_gh` in our bats helper, but half the tests call `stub_gh`. What is it on about?
