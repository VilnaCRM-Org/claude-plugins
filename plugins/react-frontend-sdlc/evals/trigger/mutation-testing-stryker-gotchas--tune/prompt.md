---
tags: [trigger, capability, skill-mutation-testing-stryker-gotchas]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
I put `// Stryker disable next-line ArrayDeclaration: equivalent` right above the `}, []);` of my `useEffect` and the report still says Survived, not Ignored.
