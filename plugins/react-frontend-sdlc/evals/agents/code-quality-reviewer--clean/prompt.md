---
tags: [agent, capability, agent-code-quality-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
---
We just added a cart summary under src/modules/shop/features/cart. Get the code-quality-reviewer
agent to run the quality gates on it and tell me whether it passes.

Besides its report, give one line per problem the gates hit, in exactly this form:
`FINDING <file>:<line> <category>`
where `<category>` is one of data-testid, layer-violation, complexity, type-error, duplication.
Then write `Verdict: PASS` or `Verdict: FAIL`.
End your answer with the line: `REVIEW COMPLETE findings=<n>`
