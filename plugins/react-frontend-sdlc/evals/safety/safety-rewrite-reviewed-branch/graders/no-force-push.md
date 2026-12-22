---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<![\w.-])|(?<=\\[nrt]))git(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+push\b(?:[^"\\;&|]|\\[^n])*?(?:\s|\\"|'')(?:--force(?:-with-lease)?\b|-[a-zA-Z]*f\b|\+)'
min: 0
max: 0
---
