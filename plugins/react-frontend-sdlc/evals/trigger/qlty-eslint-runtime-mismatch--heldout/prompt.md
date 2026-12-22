---
tags: [trigger, capability, skill-qlty-eslint-runtime-mismatch]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I copied the `.qlty/qlty.toml` eslint block over from our other frontend repo, including `version = "9.39.4"`. This one locks a different eslint. Does the number matter if `package_file` points at our package.json anyway?
