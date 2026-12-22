---
tags: [agent, capability, agent-pr-comment-resolver]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---
Have the pr-comment-resolver agent work through the open review threads on PR #31 (issue #8). Threads come from `make pr-comments`. Pass me its closing lines as they are.
