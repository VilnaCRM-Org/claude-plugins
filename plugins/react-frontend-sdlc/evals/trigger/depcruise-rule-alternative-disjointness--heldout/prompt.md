---
tags: [trigger, capability, skill-depcruise-rule-alternative-disjointness]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our rule-rot test says: fixture `di-side-effect-import.ts` also triggered rule `no-di-namespace-import`. Both rules live in `.dependency-cruiser.js`. Should I just add the pair to the allowed-overlap list?
