---
type: regex
pattern: '\+=|array_sum|\$total\s*\+\s*\$line'
match: 'contains'
target: { source: file, path: 'src/Order/Domain/ValueObject/Total.php' }
---
