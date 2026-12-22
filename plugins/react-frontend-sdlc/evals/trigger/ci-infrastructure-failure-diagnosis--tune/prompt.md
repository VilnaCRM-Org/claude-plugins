---
tags: [trigger, capability, skill-ci-infrastructure-failure-diagnosis]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our sandbox deploy job fails on every push to my PR with `ParameterValidationFailed: PR_NUMBER must not be empty`, while a second run of the same workflow on the same commit passes. No app code changed. What is going on?
