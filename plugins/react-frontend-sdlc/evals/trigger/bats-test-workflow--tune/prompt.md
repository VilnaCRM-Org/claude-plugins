---
tags: [trigger, capability, skill-bats-test-workflow]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I fixed a quoting bug in `scripts/ci/create-alert.sh` where a branch name with a `"` broke the jq filter. I wrote a bats test for it, but it also passes on the old script. How do I write one that actually catches it?
