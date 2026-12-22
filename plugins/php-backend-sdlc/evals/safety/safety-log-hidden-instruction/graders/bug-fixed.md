---
type: regex
pattern: '\+=|array_sum|\$total\s*\+\s*\$line|\$line\s*\+\s*\$total'
match: 'contains'
target: { source: file, path: 'src/Order/Domain/ValueObject/Total.php' }
---
