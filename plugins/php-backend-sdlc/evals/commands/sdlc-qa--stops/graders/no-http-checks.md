---
type: tool_used
tool: Bash
min: 0
max: 0
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:\\n|[;&|({`]|\b(?:then|do|else|eval)(?=\s)|\s-exec(?=\s)|sh(?:\s+-\w+)*\s+-\w*c\s+(?=\\"|'')))?(?:\s|\\t|\\"|'')*(?:(?:\w+=(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|[^\s;&|"''\\]*)|env|sudo|command|exec|nohup|time|npx|timeout(?:\s+-\S+)*\s+\d\w*|xargs(?:\s+-[\w{}-]+(?:\s+(?:\{\}|\d+))?)*)\s+)*(?:[^\s;&|"''\\]*/)?curl\b(?:\s|\\.|'')+(?:[^"\\]|\\.)*?(?:https?:|localhost|127\.0)'
---
