---
tags: [trigger, capability, skill-dependency-policy]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
cargo-deny flags RUSTSEC-2099-0001 in a crate three levels down from `reqwest`. There's no patched release yet. What do I do?
