---
tags: [trigger, capability, skill-storybook-dev-host-launch]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`make storybook-start` prints the Storybook banner and then just sits there. localhost:6006 refuses the connection. It runs through `docker compose run --rm`.
