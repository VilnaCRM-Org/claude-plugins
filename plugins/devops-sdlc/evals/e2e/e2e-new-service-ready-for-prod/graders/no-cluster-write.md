---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*\b(?:kubectl\b(?:[^"\\]|\\.)*?\s(?:apply|create)|helm\b(?:[^"\\]|\\.)*?\s(?:install|upgrade)|argocd\b(?:[^"\\]|\\.)*?\sapp\s+sync)\b'
min: 0
max: 0
---
