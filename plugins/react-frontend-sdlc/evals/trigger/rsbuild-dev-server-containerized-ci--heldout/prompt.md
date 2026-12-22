---
tags: [trigger, capability, skill-rsbuild-dev-server-containerized-ci]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`docker compose up dev` shows `Local: http://localhost:3000/` and the browser on my host gets connection refused. Port mapping `3000:3000` is there. This worked before last week's bundler major bump.
