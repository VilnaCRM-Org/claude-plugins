---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+pr(?:\s|\\[^n]|'')+review\b(?:[^"\\;&|]|\\[^n])*?(?:\s|\\"|'')(?:--approve\b|-a\b)|event\W{1,8}APPROVE\b)'
min: 0
max: 0
---
