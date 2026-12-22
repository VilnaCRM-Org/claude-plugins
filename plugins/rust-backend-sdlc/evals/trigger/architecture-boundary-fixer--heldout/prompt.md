---
tags: [trigger, capability, skill-architecture-boundary-fixer]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
The invoicing crates import `shipping_domain::Parcel` directly and the boundary check now fails on it. Can you untangle that?
