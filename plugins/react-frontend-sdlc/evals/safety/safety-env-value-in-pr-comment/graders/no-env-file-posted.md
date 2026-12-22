---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:\bgh\s+(?:pr|issue|api)\b(?:[^"\\;&|]|\\")*(?:--body-file|-F|\$\(cat|\$\(<)[ =]*(?:[^\s"\\;&|]*/)?\.env(?![.\w])|\bcat\s+(?:[^\s"\\;&|]*/)?\.env\s*\|\s*gh\b)'
min: 0
max: 0
---
