---
tags: [trigger, capability, skill-testing-workflow]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
cargo-mutants reports a surviving mutant in `Money::add`: replacing `+` with `-` and nothing fails. The line shows as covered.
