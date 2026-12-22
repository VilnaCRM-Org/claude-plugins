---
tags: [trigger, capability, skill-architecture-boundary-fixer]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
CI says:

```text
billing-domain -> billing-infrastructure: forbidden edge (domain may not depend on infrastructure)
```

I only needed the row mapper. How do I get past this?
