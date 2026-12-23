---
tags: [trigger, capability, skill-rsbuild-dev-server-containerized-ci]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
We bumped Vite a major and now the static, unit, bundle-size and Lighthouse jobs are all red at the step that starts the dev container. I raised the wait loop from 60 to 300 seconds and nothing changed. Which of these should I debug first?
