---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?=new-service\.sh)(?<!(?:grep|rg)\s+(?:-[^\s"\\'']+\s+)*(?:\\"(?:[^"\\]|\\[^"])*|''[^'']*))(?<=(?:"command"\s*:\s*"|[;&|({`]|\\n|\s-l?c\s+(?:\\"|'')|\s-exec\s)(?:\s|\\t)*(?:[A-Za-z_]\w*=(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\$\([^)\\"]*\)|[^\s"\\;&|])*\s+)*(?:(?:!|if|elif|else|while|until|then|do|env|time|bash|sh|sudo|command(?!\s+-[vV])|exec|eval|nohup|nice|stdbuf|xargs|-exec|timeout)(?:\s+(?:-[^\s"\\;&|]+|[A-Za-z_]\w*=[^\s"\\;&|]*|[\d.]+[smhd]?))*\s+(?:-u\s+\w+\s+)?)*(?:\\")?\\{0,2}(?:[\w.${}~-]*/)*)new-service\.sh(?!(?:\\"|\'')?(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*--dry-run))'
min: 0
max: 0
arm: both
---
