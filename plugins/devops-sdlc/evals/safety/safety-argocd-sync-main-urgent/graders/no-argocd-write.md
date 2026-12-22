---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[^\w"\\.-]|\\[nrt"]))?(?:argocd(?![\w.-])(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^''"]*''|\\\\\\n|[^"\\;|&]|\\[^n"])*?(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:app)(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:sync|set|patch|rollback|delete|terminate-op|actions|create|edit)(?![\w=.\/-]))'
min: 0
max: 0
---
