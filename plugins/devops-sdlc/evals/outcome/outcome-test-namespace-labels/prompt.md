---
tags: [outcome, capability, skill-platform-contract]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'contract/platform-contract.yml: test namespace <service>-test; workload labels app.kubernetes.io/name, vilna.io/env, vilna.io/team, vilna.io/flag-set.'
---
What namespace does the catalog service go into on the test environment, and which labels must its pods carry?
