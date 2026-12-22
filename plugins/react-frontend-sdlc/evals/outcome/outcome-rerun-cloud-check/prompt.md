---
tags: [outcome, capability, skill-qlty-transient-build-error]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/qlty-transient-build-error/SKILL.md: re-trigger once with an empty commit whose header is type(#N): subject, because commitlint rejects a bare retrigger header.'
---
qlty on my PR says "Build errored. Check the log for more information." The log stops mid-pipeline with no linter output, the qlty comment says All good, and every other check passed. The work item is 412. Write me the one command that re-triggers it.
