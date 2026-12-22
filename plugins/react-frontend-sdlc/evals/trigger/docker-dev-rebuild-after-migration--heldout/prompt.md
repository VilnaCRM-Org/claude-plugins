---
tags: [trigger, capability, skill-docker-dev-rebuild-after-migration]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Since the Node 22 base image change my dev server returns 500 with "Cannot find module '@mui/material'". The module is right there in node_modules on my machine. A colleague with a fresh clone has no problem.
