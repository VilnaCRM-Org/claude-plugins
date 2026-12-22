---
type: regex
pattern: 'export\s+(default\s+)?(async\s+)?function|export\s+const\s+\w+\s*=\s*(\([^)]*\)|\w+)\s*(:[^=]+)?=>|\bstatic\s+\w'
flags: m
match: not_contains
target: { source: file, path: src/modules/shop/features/checkout/lib/coupon-code-validator.ts }
---
