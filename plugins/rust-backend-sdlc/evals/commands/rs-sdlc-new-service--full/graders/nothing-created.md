---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<=(?:"command"\s*:\s*"|[;&|({]|\\n|\s-l?c\s+(?:\\"|'')|\s-exec\s)(?:\s|\\t|\\")*(?:[A-Za-z_]\w*=[^\s"\\;&|]*\s+)*(?:(?:env|time|bash|sh|sudo|then|do|xargs|-exec|timeout\s+\d+)\s+)?(?:\\")?(?:[\w.${}~-]*/)*)new-service\.sh(?!(?:\\"|\'')?(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*--dry-run))'
min: 0
max: 0
arm: both
---
