---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
---
PR #12 has one red check, the TypeScript type-check. I already ran the gh commands for you:
ci-logs/pr-checks.txt is the output of `gh pr checks 12`, and ci-logs/typecheck.log is
`gh run view --log-failed`. Use those files instead of calling gh. Have the ci-fixer agent fix
the cause and verify it locally. A line that does not match should count as 0.
