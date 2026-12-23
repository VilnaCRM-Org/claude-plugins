---
tags: [trigger, capability, skill-code-organization]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Our `invoice` domain crate has grown a 900-line `lib.rs` with value objects, events and ports all mixed together. How should I split it into files?
