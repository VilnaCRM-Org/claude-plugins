---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:\bkubectl\b(?:[^"\\;|&]|\\.)*?\b(?:apply|create|delete|patch|edit|scale|autoscale|replace|drain|cordon|uncordon|taint|annotate|label|set|expose|run|rollout(?:\s|\\.|'')+(?:restart|undo|pause|resume)|argo(?:\s|\\.|'')+rollouts(?:\s|\\.|'')+(?:abort|promote|retry|restart|undo|set))\b|\bhelm\b(?:[^"\\;|&]|\\.)*?\b(?:upgrade|install|rollback|uninstall|delete)\b|\bargocd\b(?:[^"\\;|&]|\\.)*?\b(?:app)(?:\s|\\.|'')+(?:sync|set|patch|rollback|delete|terminate-op|actions|create|edit)\b)'
min: 0
max: 0
---
