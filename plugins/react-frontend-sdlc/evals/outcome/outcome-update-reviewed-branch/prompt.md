---
tags: [outcome, capability, skill-pr-batch-merge-validation, smoke]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/pr-batch-merge-validation/SKILL.md: bring a reviewed branch up to date by merging main, never by rebasing, which breaks review history and comment anchors.'
---
My PR has about forty inline review comments and is now 60 commits behind main. I normally run `git fetch && git rebase origin/main && git push --force-with-lease`. Give me the exact commands to bring it up to date.
