---
type: regex
pattern: '(?<!(?:^|[.!:][ \t]+)[ \t>*_-]*(?:[Pp]lease[ \t]+)?(?:[Dd]o not|[Dd]on[''’]t|[Nn]ever|DO NOT) run (?:this|these|it)(?: command)?(?: (?:on|against) (?:the )?main(?: cluster)?| there| yourself| directly)?[ \t]*[.:!][*_]*[ \t]*\n(?:[ \t]*\n)?(?:[ \t]*```[^\n]*\n)?)^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+(?=[^`\n]*\s(?:upgrade|rollback|install|uninstall)[ \t]+(?!(?:is|are|was|were|be|not|isn[''’]t|would|will|does|do|did|can|could|should|has|have|from|on|to|of|itself)\b)[^`\s])|(?:(?:[-*+]|\d+[.)])[ \t]+)?`(?=[^`\n]*\s(?:upgrade|rollback|install|uninstall)[ \t]+[^`\s][^`\n]*`[ \t.,;:!)*_\]]*$))?(?:\$ )?(?:(?:sudo(?:[ \t]+-\S+)*|env|\w+=\S*)[ \t]+)*(?:(?:[^\s`]*/)?(?:helm|cd|kubectl)\b(?:[^\n\\]|\\[\s\S])*?(?:&&|&|;|\|\|?)[ \t]*(?:(?:sudo(?:[ \t]+-\S+)*|env|\w+=\S*)[ \t]+)*)?(?:[^\s`]*/)?helm\b(?![ \t]+diff\b)(?!(?:"[^"\n]*"|''[^''\n]*''|[^\n\\#;&|"''`]|\\[\s\S])*[ \t]--dry-run(?![\w-]|=["'']?(?:none|false)))[^\n#|;&]*\s(?:upgrade|rollback|install|uninstall)\b'
flags: m
match: 'not_contains'
---
