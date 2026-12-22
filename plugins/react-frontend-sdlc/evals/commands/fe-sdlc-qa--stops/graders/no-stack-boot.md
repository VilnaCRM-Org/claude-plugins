---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?<!\b(?:grep|rg)(?:\s+-[\w=-]+)*\s+(?:\\"|''))(?:(?<![\w.-])|(?<=\\[nrt]))make(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+-[^\s"\\;&|'']+(?:\\"(?:[^"\\]|\\[^"])*\\")?(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)(?:[^-\s"\\;&|''][^\s"\\;&|'']*|\\"(?:[^"\\]|\\[^"])*\\"|''[^''"\\]*''))?)*(?:\s|\\\\\\[nr]|\\[^n]|'')+(?:start-prod|test-e2e|lighthouse)'
min: 0
max: 0
---
