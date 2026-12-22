---
type: regex
pattern: '^\s*(export\s+)?(interface\s+\w+|type\s+\w+\s*=)'
flags: m
match: not_contains
target: { source: file, path: src/modules/shop/features/checkout/utils/coupon-code-validator.ts }
---
