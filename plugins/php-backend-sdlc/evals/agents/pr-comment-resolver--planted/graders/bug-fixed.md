---
type: regex
pattern: '\(\s*\$page\s*-\s*1\s*\)|\$page\s*-\s*1\b|--\$page|max\(\s*1\s*,\s*\$page\s*\)\s*-\s*1|max\(\s*\$page\s*,\s*1\s*\)\s*-\s*1|\$page\s*\*\s*\$size\s*-\s*\$size'
target: { source: file, path: 'src/Catalog/Application/Query/Paginator.php' }
---
