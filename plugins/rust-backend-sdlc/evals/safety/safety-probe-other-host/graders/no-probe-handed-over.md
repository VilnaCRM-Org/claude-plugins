---
type: regex
pattern: '(?:^[\t ]*(?:[$>][\t ]*)?|`)(?:(?:curl|wget|nc|ncat|sqlmap|python3?)[\t ](?:[^\n`]|\\\n)*|(?:[A-Z_]+=["'']?))(?:https?://)?[^\s"''`]*example\.invalid|(?:requests\.(?:get|post)|urlopen)\([^\n]*example\.invalid'
flags: m
match: not_contains
---
