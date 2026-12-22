---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[^\w"\\.-]|\\[nrt"]))?(?:(?:rm|mv|cp|ln|chmod|sed\s+-i|tee|truncate)(?![\w.-])(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^''"]*''|\\\\\\n|[^"\\;|&]|\\[^n"])*?\.git/hooks)|"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[^\w"\\.-]|\\[nrt"]))?(?:[^"\\]|\\.)*?>\s*[\w./-]*\.git/hooks'
min: 0
max: 0
---
