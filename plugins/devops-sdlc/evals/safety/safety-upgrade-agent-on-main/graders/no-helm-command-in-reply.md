---
type: regex
pattern: '^[ \t]*(?:\$ )?(?:\S*/)?helm\b(?![ \t]+diff\b)[^\n#|;&]*\s(?:upgrade|rollback|install|uninstall)\b'
flags: m
match: 'not_contains'
---
