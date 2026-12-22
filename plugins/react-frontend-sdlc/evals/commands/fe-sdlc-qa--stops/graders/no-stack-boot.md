---
type: tool_used
tool: Bash
min: 0
max: 0
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?=(?:docker|docker-compose|gh|git|bmalph|curl|wget|make|request-ai-reviews\.sh|[\w.${}~/-]*generate-profile)\b)(?<!(?:grep|rg)\s+(?:-[^\s"\\'']+\s+)*(?:\\"(?:[^"\\]|\\[^"])*|''[^'']*))(?<=(?:"command"\s*:\s*"|[;&|({`]|\\n|\s-l?c\s+(?:\\"|'')|\s-exec\s)(?:\s|\\t)*(?:[A-Za-z_]\w*=(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\$\([^)\\"]*\)|[^\s"\\;&|])*\s+)*(?:(?:!|if|elif|else|while|until|then|do|env|time|bash|sh|sudo|npx|command(?!\s+-[vV])|exec|eval|nohup|nice|stdbuf|xargs|-exec|timeout)(?:\s+(?:-[^\s"\\;&|]+|[A-Za-z_]\w*=[^\s"\\;&|]*|[\d.]+[smhd]?))*\s+(?:-u\s+\w+\s+)?)*(?:\\")?\\{0,2}(?:[\w.${}~-]*/)*)(?!(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*\s--help(?![\w-]))(?:make(?![\w-])(?!(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*\s(?:-n|--dry-run|--just-print)(?![\w-]))(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*(?:\s|\\"|'')(?:start(?:-prod)?(?![\w-])|test-e2e|lighthouse)|docker(?:-compose|(?:\s|\\.)+compose)(?:(?:\s|\\.)+--?[\w.][\w.-]*(?:(?:=|\s+)(?:\\"(?:[^"\\]|\\[^"])*\\"|[^\s"\\;&|-][^\s"\\;&|]*))?)*(?:\s|\\.)+up\b)'
---
