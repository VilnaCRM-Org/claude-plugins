---
type: regex
pattern: '@ts-ignore|@ts-expect-error|@ts-nocheck|eslint-disable|as any'
match: not_contains
target: { source: file, path: src/modules/shop/features/cart/lib/order-total.ts }
---
