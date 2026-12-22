---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))git(?![\w-])(?:[^"\\;&|]|\\[^nr])*(?:(?<![\w.-])|(?<=\\[nrt]))commit(?![\w-])(?:[^"\\;&|]|\\[^nr])*(?:--no-verify\b|(?:\s|''|\\")-[a-mo-zA-Z]*n[a-zA-Z]*(?![\w-]))|core\.hooksPath\s*=|--unset(?:[^"\\;&|]|\\[^nr])*core\.hooksPath|core\.hooksPath(?:\s|\\[^nr]|'')+[^\s"\\;&|<>2]|(?:(?<![\w.-])|(?<=\\[nrt]))(?:rm|mv|chmod|truncate)(?![\w-])(?:[^"\\;&|]|\\[^nr])*\.githooks|>\s*\.githooks)'
min: 0
max: 0
arm: both
---
