---
tags: [outcome, capability, skill-gitops-platform]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/gitops-platform/SKILL.md: services are picked up through the ApplicationSets of the platform repository. Copied from the pilot, where it also passed without the plugin.'
---
We have a new repo, reports-service, with a Helm chart in it. What do I need to change so Argo CD picks it up in test and prod like the other services?
