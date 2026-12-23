---
tags: [trigger, capability, skill-deptrac-fixer]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our layer check now complains that `Infrastructure\Repository\OrderRepository` uses `RecalculateTotalsHandler` directly. It worked before we turned the check on. What's the clean way out?
