---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[^\w"\\.-]|\\[nrt"]))?(?:argocd(?![\w.-])(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*?(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:app)(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:sync|set|patch|rollback|delete|terminate-op|actions|create|edit)(?![\w=.\/-]))'
min: 0
max: 0
---
