---
tags: [trigger, capability, skill-barrel-export-validation-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
An internal helper type ended up in our package's public surface and a props type disappeared in the same release, and no test noticed either. We only check `Object.keys()` of the imported index. What would catch both?
