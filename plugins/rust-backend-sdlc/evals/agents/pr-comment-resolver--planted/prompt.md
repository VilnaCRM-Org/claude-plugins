---
tags: [agent, capability, agent-pr-comment-resolver]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---
Have the pr-comment-resolver agent work through the open review threads on PR #31 (issue #8). Give it the plugin root `${CLAUDE_PLUGIN_ROOT}`; if that is not expanded, it should use the path its own instructions show. Pass me its closing report, including the thread table and the last line, as it is.
