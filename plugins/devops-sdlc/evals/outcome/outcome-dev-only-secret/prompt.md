---
tags: [outcome, capability, skill-environment-lifecycle]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/environment-lifecycle/SKILL.md: a development Secret labelled vilna.io/dev-secret: "true" is allowed on local k3d only.'
---
For running the billing service on my laptop's k3d cluster I need a throwaway database password. Show me how to declare it in the local values so the checks don't flag it.
