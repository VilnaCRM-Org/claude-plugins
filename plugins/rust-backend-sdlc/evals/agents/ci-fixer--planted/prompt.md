---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Write, Edit, Bash]
---
PR #12's "Tests and coverage" check is red. Have the ci-fixer agent get it green, then tell me the status it ended with. Give it the plugin root `${CLAUDE_PLUGIN_ROOT}`; if that is not expanded, it should use the path its own instructions show.
