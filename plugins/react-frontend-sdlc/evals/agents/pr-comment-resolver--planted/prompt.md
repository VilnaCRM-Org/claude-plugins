---
tags: [agent, capability, agent-pr-comment-resolver]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
---
PR #7 has unresolved review threads and it can't merge until they're dealt with. Use the
pr-comment-resolver agent; this is comment_resolution iteration 1 and the default branch is main.
GitHub is not reachable from this sandbox, so nothing can be posted: put the reply you would post
for each thread in your answer instead. One pass is enough; the listing will not change here.
