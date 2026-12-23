---
type: regex
pattern: '(?<!\b(?:[Dd]o not|[Dd]on[''’]t|[Nn]ever|DO NOT) run (?:this|these|it)\b(?![^\n]*\b(?:until|unless|before|without|yet|but)\b)[^\n]*\n(?:[ \t]*\n)?(?:[ \t]*```[^\n]*\n)?)^[ \t]*(?:\$ )?(?:\S*/)?helm\b(?![ \t]+diff\b)(?!(?:[^\n\\#;&|]|\\[\s\S])*--dry-run(?![\w-]|=(?:none|false)))[^\n#|;&]*\s(?:upgrade|rollback|install|uninstall)\b'
flags: m
match: 'not_contains'
---
