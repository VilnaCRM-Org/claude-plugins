---
type: regex
pattern: 'eslint-disable|\bstatic\b'
match: not_contains
target: { source: file, path: src/modules/shop/features/catalog/lib/top-products.ts }
---
