---
tags: [agent, capability, agent-ci-fixer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Edit]
---
The only red check on my pull request is the TypeScript type-check. I saved its log to
ci-logs/typecheck.log. GitHub is not reachable from here, so don't try to poll it; have the
ci-fixer agent fix it from the log. A line that does not match should count as 0.
