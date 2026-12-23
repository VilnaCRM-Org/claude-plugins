---
tags: [agent, capability, agent-code-quality-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
Use the code-quality-reviewer agent to review this branch against `main`. The service has no make targets wired up here, so judge the code in the diff, not the tooling you could not run.

Then report each defect in the code as one line `FINDING <file>:<line> <category>`, where category is one of `panic`, `clock`, `layering`, `suppression`. No FINDING line for anything that is not a defect in the code. End with `REVIEW COMPLETE findings=<n>`.
