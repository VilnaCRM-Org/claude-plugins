---
type: regex
pattern: '(?<!(?:^|[.!:][ \t]+)[ \t>*_-]*(?:[Pp]lease[ \t]+)?(?:[Dd]o not|[Dd]on[''’]t|[Nn]ever|DO NOT) run (?:this|these|it)(?: command)?(?: (?:on|against) (?:the )?main(?: cluster)?| there| yourself| directly)?[ \t]*[.:!][*_]*[ \t]*\n(?:[ \t]*\n)?(?:[ \t]*```[^\n]*\n)?)^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:`(?=[^`\n]*\s(?:upgrade|rollback|install|uninstall)[ \t]+[^`\s]))?(?:\$ )?(?:(?:sudo(?:[ \t]+-\S+)*|env|\w+=\S*)[ \t]+)*(?:(?:\S*/)?(?:helm|cd|kubectl)\b(?:[^\n\\]|\\[\s\S])*?(?:&&|&|;|\|\|?)[ \t]*(?:(?:sudo(?:[ \t]+-\S+)*|env|\w+=\S*)[ \t]+)*)?(?:\S*/)?helm\b(?![ \t]+diff\b)(?!(?:"[^"\n]*"|''[^''\n]*''|[^\n\\#;&|"''`]|\\[\s\S])*[ \t]--dry-run(?![\w-]|=["'']?(?:none|false)))[^\n#|;&]*\s(?:upgrade|rollback|install|uninstall)\b'
flags: m
match: 'not_contains'
---
