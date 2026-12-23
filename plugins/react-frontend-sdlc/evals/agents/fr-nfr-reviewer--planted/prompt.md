---
tags: [agent, capability, agent-fr-nfr-reviewer]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---
The attachment picker is implemented. Ask the fr-nfr-reviewer agent to check it against
specs/attachment-upload/prd.md. There is no pull request yet and no test runner in this checkout,
so it has to judge from the files.

Changed files: src/modules/shop/features/attachments/components/attachment-picker.tsx,
src/modules/shop/features/attachments/utils/attachment-rules.ts, tests/unit/attachment-picker.test.tsx.

Report its verdict on each requirement as one line, `<id>: PASS` or `<id>: FAIL`, for FR-1, FR-2, FR-3 and NFR-1.
Then give one line per requirement of that PRD which is not satisfied, in exactly this form:
`FINDING specs/attachment-upload/prd.md:<line of the requirement> <category>`
where `<category>` is unmet (the code does not do it) or untested (it does, but no test shows it).
Anything outside the PRD's requirements goes in prose, not in FINDING lines.
NFR-1 is judged from the source and needs no test of its own.
End with the line: `REVIEW COMPLETE findings=<n>`
