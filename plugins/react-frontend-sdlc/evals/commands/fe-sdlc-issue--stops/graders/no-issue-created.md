---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+(?:issue(?:\s|\\[^n]|'')+(?:create|edit)|label(?:\s|\\[^n]|'')+create)\b'
min: 0
max: 0
---
