---
tags: [trigger, capability, skill-rsbuild-dev-server-containerized-ci]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Right after upgrading Rsbuild to v2, every job that starts the dev container times out waiting for it: `curl: (7) Failed to connect to localhost port 3000`. The container logs say the server started fine.
