---
type: regex
pattern: 'sku\s*===\s*sku\)\s*!?\.price'
match: not_contains
target: { source: file, path: src/modules/shop/features/cart/lib/order-total.ts }
---
