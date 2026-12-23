---
tags: [trigger, capability, skill-security-audit]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Before we open the API to partners, go over our Rust service for ways a tenant could read or change another tenant's data, and anything else an attacker would try.
