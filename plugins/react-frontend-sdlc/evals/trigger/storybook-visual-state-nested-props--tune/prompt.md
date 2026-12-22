---
tags: [trigger, capability, skill-storybook-visual-state-nested-props]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
My screenshot test opens `iframe.html?id=tabbar--default&args=tabs[1].active:true` and the baseline looks exactly like the inactive state. No error.
