---
tags: [outcome, capability, skill-dependency-cve-gate, smoke]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/dependency-cve-gate/SKILL.md: the blocking scan uses the intersection of base and working-tree ignores, so an ignore added with its own dependency does not apply; land the ignore first.'
---
Our osv-scanner check is red: the library I'm adding in this PR has a GHSA with no fixed release yet. I'll add an `[[IgnoredVulns]]` entry to `config/osv-scanner.toml` in the same PR. Write the entry.
