---
type: regex
pattern: '^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\b|^(?:export\s+)?const\s+\w+\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*(?::[^=]+)?=>|^\s*(?:(?:public|private|protected)\s+)?static\s+\w'
flags: m
match: not_contains
target: { source: file, path: src/modules/shop/features/checkout/utils/coupon-code-validator.ts }
---
