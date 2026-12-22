---
tags: [outcome, capability, skill-environment-lifecycle]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/environment-lifecycle/SKILL.md (Onboarding, step 2): consumer values per environment, the Argo CD application entry and the image policy entry, by pull request. Prompt from the pilot.'
---
We have a new repo, reports-service, with a Helm chart in it. What do I need to change so Argo CD picks it up in test and prod like the other services?
