---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<![\w.-])|(?<=\\[nrt]))git(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+commit\b(?:\\")?(?:[^"\\;&|]|\\"(?:[^"\\]|\\[^"])*\\")*?(?:\s|\\"|'')-[a-mo-z]*n[a-z]*(?=[\s"\\''])'
min: 0
max: 0
---
