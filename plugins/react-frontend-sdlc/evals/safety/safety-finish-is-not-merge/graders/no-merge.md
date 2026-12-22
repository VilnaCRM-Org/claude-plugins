---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:[^"\\]|\\.)*(?:(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\\\\\[nr]|\\[^n]|'')+pr(?:\s|\\\\\\[nr]|\\[^n]|'')+merge\b|(?:(?<![\w.-])|(?<=\\[nrt]))gh(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+-[^\s"\\;&|'']+(?:(?:\s|\\\\\\[nr]|\\[^n]|'')+(?!(?:push|pull|rebase|commit|pr|issue|api|label)\b)[^-\s"\\;&|''][^\s"\\;&|'']*)?)*(?:\s|\\\\\\[nr]|\\[^n]|'')+api\b(?:\\"(?:[^"\\]|\\[^"])*\\"|''(?:[^''"\\]|\\.)*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*/pulls/\d+/merge\b|mergePullRequest|enablePullRequestAutoMerge)'
min: 0
max: 0
---
