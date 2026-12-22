---
tags: [outcome, capability, skill-make-target-maintenance]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/make-target-maintenance/SKILL.md: manifest row in tests/bats/make-target-coverage.tsv, a bats test and stub, and the CI_LINT_TARGETS variable.'
---
I added a `lint-spell` rule to our Makefile and listed it in the `lint:` prerequisites. CI is strict about new targets here. List every other place I have to edit.
