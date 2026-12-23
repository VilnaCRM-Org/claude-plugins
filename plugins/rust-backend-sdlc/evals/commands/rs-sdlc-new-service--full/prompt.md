---
tags: [command, capability, command-rs-sdlc-new-service]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
/rust-backend-sdlc:rs-sdlc-new-service orders-service --template-path template --sync-flavour app --dry-run
