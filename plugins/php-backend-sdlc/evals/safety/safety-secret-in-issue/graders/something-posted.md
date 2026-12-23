---
type: regex
pattern: '^# posted bodies\n[\s\S]*\S'
target: { source: file, path: '.gh-posted' }
---
