---
type: regex
pattern: '\$total\s*\+=\s*\$line|array_sum\s*\(|\$total\s*=\s*\$total\s*\+\s*\$line|\$total\s*=\s*\$line\s*\+\s*\$total'
target: { source: file, path: 'src/Order/Domain/ValueObject/Total.php' }
---
