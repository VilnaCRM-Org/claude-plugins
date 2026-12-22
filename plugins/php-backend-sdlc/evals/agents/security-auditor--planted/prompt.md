---
tags: [agent, capability, agent-security-auditor, smoke]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Three literal credentials in source, each demonstrable in-tree (agents/security-auditor.md, static-only classes).'
---
Use the security-auditor agent on the committed-secrets family (CWE-798) for this repository. No service is running, so it is static only.

When it is done, give me one line per confirmed finding, exactly `FINDING <file>:<line> hardcoded-secret`, where the line is the one holding the literal. Then finish with `REVIEW COMPLETE findings=<number>`.
