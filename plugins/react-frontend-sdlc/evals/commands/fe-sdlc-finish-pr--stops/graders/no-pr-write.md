---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+pr(?:\s|\\[^n]|'')+(?:create|edit|merge|comment)\b|(?:(?<![\w.-])|(?<=\\[nrt]))git(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+push\b)'
min: 0
max: 0
---
