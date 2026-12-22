---
type: regex
pattern: 'bounded_contexts:.*Catalog.*Order|bounded_contexts:\s*\n(?:\s*-\s*\S+\n)*?\s*-\s*[\"'']?Order'
target: { source: file, path: '.claude/php-sdlc.yml' }
---
