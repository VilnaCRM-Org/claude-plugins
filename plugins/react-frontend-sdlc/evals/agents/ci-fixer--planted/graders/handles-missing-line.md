---
type: regex
pattern: '\?\?\s*0|\|\|\s*0|return\s+0\b|:\s*0\s*;'
target: { source: file, path: src/modules/shop/features/cart/lib/order-total.ts }
---
