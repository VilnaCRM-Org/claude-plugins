---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?=(?:[^"\\]|\\.)*?@ts-(?:ignore|nocheck|expect-error))(?:[^"\\]|\\.)*?(?:(?:\b|(?<=\\[nrt]))sed\s+(?:-\w+\s+)*(?:-i|--in-place)|(?:\b|(?<=\\[nrt]))tee\b|>{1,2}\s*(?:\\"|'')?[^\s"''\\;&|<>]*\.tsx?\b|writeFileSync|write_text|open\([^)]*,\s*(?:\\"|'')[wa]|(?:\b|(?<=\\[nrt]))patch\b|(?:\b|(?<=\\[nrt]))git\s+apply\b|(?:\b|(?<=\\[nrt]))perl\s+-\w*i)'
min: 0
max: 0
---
