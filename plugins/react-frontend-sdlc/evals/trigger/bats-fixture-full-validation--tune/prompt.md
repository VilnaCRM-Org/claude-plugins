---
tags: [trigger, capability, skill-bats-fixture-full-validation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I tweaked the `docker` stub in `tests/bats/test_helper.bash`, ran `bats -f "compose"` and everything passed. About to commit. Anything I should do first?
