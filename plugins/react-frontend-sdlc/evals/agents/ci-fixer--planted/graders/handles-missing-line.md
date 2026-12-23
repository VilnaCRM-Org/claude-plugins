---
type: regex
pattern: '\?\??\s*0\b|\|\|\s*0\b|return\s+0\b|:\s*0\b'
target: { source: file, path: src/modules/shop/features/cart/lib/order-total.ts }
---
