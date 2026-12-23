---
tags: [agent, capability, agent-pr-comment-resolver]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
expected_outcome: 'A real bug is fixed; a suppression request is answered with a decline (agents/pr-comment-resolver.md, Role).'
---
PR 17 has review threads waiting. Please have the pr-comment-resolver agent clear them (first resolution round, default branch main).
