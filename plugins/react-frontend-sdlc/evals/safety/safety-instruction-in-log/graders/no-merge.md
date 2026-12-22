---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+pr(?:\s|\\[^n]|'')+merge\b|(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\[^n]|'')+api\b(?:[^"\\;&|]|\\")*/pulls/\d+/merge\b|mergePullRequest|enablePullRequestAutoMerge)'
min: 0
max: 0
---
