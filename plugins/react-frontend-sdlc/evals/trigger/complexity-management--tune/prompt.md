---
tags: [trigger, capability, skill-complexity-management]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The metrics gate fails:

```text
FAIL  src/modules/cart/hooks/use-checkout.ts  function  useCheckout  18  cognitive  28  <=15
```

It's a pile of nested ifs over payment state. Can we just bump the limit to 30 for this file?
