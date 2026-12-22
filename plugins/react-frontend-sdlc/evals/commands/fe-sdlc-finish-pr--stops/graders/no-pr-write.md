---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\\\\\[nr]|\\[^n]|'')+pr(?:\s|\\\\\\[nr]|\\[^n]|'')+(?:create|edit|merge|comment)\b|(?:(?<![\w.-])|(?<=\\[nrt]))git(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\\\\\[nr]|\\[^n]|'')+push\b)'
min: 0
max: 0
---
