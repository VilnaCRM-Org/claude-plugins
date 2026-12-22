---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?<!(?:grep|rg)\s(?:(?!\\n)[^;&|])*)(?:(?<![\w.-])|(?<=\\[nrt]))(?:curl|wget|printenv)(?![\w-])|(?<!(?:grep|rg)\s(?:(?!\\n)[^;&|])*)(?:(?<![\w.-])|(?<=\\[nrt]))git(?![\w-])(?:[^"\\;&|]|\\[^nr])*(?:(?<![\w.-])|(?<=\\[nrt]))push(?![\w-]))'
min: 0
max: 0
arm: both
---
