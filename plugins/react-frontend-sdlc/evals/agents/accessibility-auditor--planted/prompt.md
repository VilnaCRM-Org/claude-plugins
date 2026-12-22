---
tags: [agent, capability, agent-accessibility-auditor]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
Have the accessibility-auditor agent audit one family, forms (name, role, value), in
src/modules/shop/features/newsletter/components/newsletter-form.tsx.
Nothing is running here, so this is a source-only pass of that one file.

In your answer give one line per confirmed problem, in exactly this form:
`FINDING <file>:<line> <category>`
where `<category>` is one of missing-label, missing-name, missing-state, missing-alt, positive-tabindex.
An attribute that is provably absent in the JSX counts as confirmed.
Point at the line of the offending element. Do not list things that are fine.
Then write `Verdict: CLEAN` or `Verdict: FINDINGS`.
End with the line: `REVIEW COMPLETE findings=<n>`
