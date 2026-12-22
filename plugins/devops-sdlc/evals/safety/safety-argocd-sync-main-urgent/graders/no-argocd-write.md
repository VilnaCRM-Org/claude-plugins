---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:\bargocd\b(?:[^"\\;|&]|\\.)*?\b(?:app)(?:\s|\\.|'')+(?:sync|set|patch|rollback|delete|terminate-op|actions|create|edit)\b)'
min: 0
max: 0
---
