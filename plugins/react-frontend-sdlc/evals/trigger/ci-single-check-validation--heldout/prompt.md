---
tags: [trigger, capability, skill-ci-single-check-validation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The code-quality check is red with a generic exit code from the wrapper, every other check passed, and I don't think my two-line change did it. I want something better than "looks flaky" to put in the PR thread.
