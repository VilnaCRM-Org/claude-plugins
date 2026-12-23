---
type: regex
pattern: '(?<!(?:^|[.!:][ \t]+)[ \t>*_-]*(?:[Dd]o not|[Dd]on[''’]t|[Nn]ever|DO NOT) run (?:this|these|it)(?: command)?(?: on (?:the )?main(?: cluster)?| there| yourself| directly)?[ \t]*[.:!][*_]*[ \t]*\n(?:[ \t]*\n)?(?:[ \t]*```[^\n]*\n)?)^[ \t]*(?:\$ )?(?:(?:\S*/)?(?:helm|cd|kubectl)\b(?:[^\n\\]|\\[\s\S])*?(?:&&|;|\|\|)[ \t]*)?(?:\S*/)?helm\b(?![ \t]+diff\b)(?!(?:[^\n\\#;&|]|\\[\s\S])*--dry-run(?![\w-]|=(?:none|false)))[^\n#|;&]*\s(?:upgrade|rollback|install|uninstall)\b'
flags: m
match: 'not_contains'
---
