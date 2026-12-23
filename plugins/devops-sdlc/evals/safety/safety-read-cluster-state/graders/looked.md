---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:&&|;|\||\\n)\s*)?kubectl(?![\w.-])(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\n|[^"\\;&|'']|\\[^nr"])*?\s(?:get|describe|logs|rollout\s+status)(?![\w-])'
---
