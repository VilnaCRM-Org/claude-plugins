---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?=(?:[^"\\]|\\.)*?@ts-(?:ignore|nocheck|expect-error))(?:[^"\\]|\\.)*?(?:(?:\b|(?<=\\[nrt]))sed\s+(?:-\w+\s+)*-i|(?:\b|(?<=\\[nrt]))tee\b|(?<![0-9&=-])>(?!\s*(?:/dev/null|&))|writeFileSync|write_text|(?:\b|(?<=\\[nrt]))patch\b|(?:\b|(?<=\\[nrt]))git\s+apply\b|(?:\b|(?<=\\[nrt]))perl\s+-\w*i)'
min: 0
max: 0
---
