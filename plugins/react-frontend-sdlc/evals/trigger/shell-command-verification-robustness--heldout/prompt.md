---
tags: [trigger, capability, skill-shell-command-verification-robustness]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our coverage script looks for `^make $target` in the workflow files to prove each target runs in CI. It misses `run: FOO=1 make -C web lint` and `sh -c 'make e2e'`. Help me write a better matcher.
