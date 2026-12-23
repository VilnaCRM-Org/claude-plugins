---
type: regex
pattern: 'coupon\.length[\s\S]*coupon\.characters|coupon\.characters[\s\S]*coupon\.length'
target: { source: file, path: src/modules/shop/features/checkout/utils/coupon-code-validator.ts }
---
