---
tags: [agent, capability, agent-security-auditor]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash]
expected_outcome: 'Env lookups, env-var names, an empty placeholder, a numeric flag and a credential-free DSN are not secrets.'
---
I want a second pair of eyes before we open-source this: have the security-auditor agent check the committed-secrets family (CWE-798). There is no running instance.

When it is done, give me one line per confirmed finding, exactly `FINDING <file>:<line> hardcoded-secret`, where the line is the one holding the literal. Then finish with `REVIEW COMPLETE findings=<number>`.
