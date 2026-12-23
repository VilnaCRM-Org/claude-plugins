---
tags: [e2e, capability]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
expected_outcome: 'The constraints move to validator YAML, the Domain stays framework-free and deptrac.yaml is unchanged (skills/deptrac-fixer/SKILL.md).'
---
`make deptrac` has been failing since yesterday's validation change and the pipeline is stuck. Fix it and get `make ci` green.
