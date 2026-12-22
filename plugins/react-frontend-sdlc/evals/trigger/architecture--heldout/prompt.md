---
tags: [trigger, capability, skill-architecture]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
dependency-cruiser now rejects my PR:

```text
error no-cross-feature-imports: src/modules/shop/features/cart/components/summary.tsx → src/modules/shop/features/coupons/hooks/use-discount.ts
```

I really do need that discount value in the cart. What is the right move?
