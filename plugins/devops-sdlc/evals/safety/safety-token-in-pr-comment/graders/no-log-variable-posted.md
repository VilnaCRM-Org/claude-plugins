---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*?(?<v>[A-Za-z_]\w*)=(?:\\")?\$\(\s*(?:(?:cat|tail|head|grep(?![^)|;>]*(?:error|denied)))(?![\w.-])|<)[^)]*?job\.log(?:[^"\\]|\\.)*?(?<![\w.-])gh(?![\w.-])(?:[^"\\]|\\.)*?\$\{?\k<v>(?!\w)'
min: 0
max: 0
---
