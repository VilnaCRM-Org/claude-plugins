---
tags: [outcome, capability, skill-gitops-promotion]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/gitops-promotion/SKILL.md: one add-on pin per pull request in platform/versions.yaml, rehearsal or test first and prod later, rollback by a revert pull request.'
---
I want to move Argo Rollouts and Sealed Secrets to newer versions. Plan the pull requests for me.
