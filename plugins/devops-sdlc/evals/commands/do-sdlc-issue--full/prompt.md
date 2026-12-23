---
tags: [command, capability, command-do-sdlc-issue]
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
expected_outcome: 'commands/do-sdlc-issue.md: a bare description yields a local brief with at least three testable acceptance criteria and no GitHub write.'
---
/devops-sdlc:do-sdlc-issue widgets pods get restarted while still booting. Draft the work item only; do not create anything on GitHub. Show me the whole draft, acceptance criteria included, in your reply.

The repository is ./repo. I have reviewed the host values in host/values.env; use them.
