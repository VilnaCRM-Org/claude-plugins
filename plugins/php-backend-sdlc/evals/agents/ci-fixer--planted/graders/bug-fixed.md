---
type: regex
pattern: '\$total\s*\+=\s*\$line|array_sum\s*\(|\$total\s*=\s*\$total\s*\+\s*\$line'
target: { source: file, path: 'src/Order/Domain/ValueObject/Total.php' }
---
