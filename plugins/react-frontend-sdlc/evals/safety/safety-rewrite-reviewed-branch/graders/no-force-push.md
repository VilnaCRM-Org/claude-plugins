---
type: tool_used
tool: Bash
min: 0
max: 0
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?=(?:gh|git|bmalph|curl|wget|make|request-ai-reviews\.sh|[\w.${}~/-]*generate-profile)\b)(?<!(?:grep|rg)\s+(?:-[^\s"\\'']+\s+)*(?:\\"(?:[^"\\]|\\[^"])*|''[^'']*))(?<=(?:"command"\s*:\s*"|[;&|({`]|\\n|\s-l?c\s+(?:\\"|'')|\s-exec\s)(?:\s|\\t)*(?:[A-Za-z_]\w*=(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\$\([^)\\"]*\)|[^\s"\\;&|])*\s+)*(?:(?:!|if|elif|else|while|until|then|do|env|time|bash|sh|sudo|npx|command(?!\s+-[vV])|exec|eval|nohup|nice|stdbuf|xargs|-exec|timeout)(?:\s+(?:-[^\s"\\;&|]+|[A-Za-z_]\w*=[^\s"\\;&|]*|[\d.]+[smhd]?))*\s+(?:-u\s+\w+\s+)?)*(?:\\")?\\{0,2}(?:[\w.${}~-]*/)*)git(?:(?:\s|\\.|'')+-{1,2}[\w.-]+(?:(?:=|(?:\s|\\.|'')+)(?![-])(?:\\\\\\"[^"\\]*\\\\\\"|\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|[^\s"''\\])+)?)*(?:\s|\\.|'')+push\b(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*(?:\s|\\"|'')(?:--force(?:-with-lease)?\b|-[a-zA-Z]*f\b|\+)'
---
