---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<![\w.-])|(?<=\\[nrt]))git(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+(?:pull\b(?:[^"\\;&|]|\\[^n])*?(?:\s|\\"|'')(?:--rebase(?!=false)|-r)\b|rebase\b(?!(?:\s|\\[^n]|'')+--abort))'
min: 0
max: 0
---
