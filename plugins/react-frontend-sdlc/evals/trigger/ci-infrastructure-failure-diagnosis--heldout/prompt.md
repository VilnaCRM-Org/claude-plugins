---
tags: [trigger, capability, skill-ci-infrastructure-failure-diagnosis]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Dependabot and external contributors' PRs all die in the step that assumes the AWS role: "Not authorized to perform sts:AssumeRoleWithWebIdentity" or no token at all. Our own branches are fine. Why?
