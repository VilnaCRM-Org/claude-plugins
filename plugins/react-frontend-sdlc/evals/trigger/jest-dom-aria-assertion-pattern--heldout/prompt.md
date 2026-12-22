---
tags: [trigger, capability, skill-jest-dom-aria-assertion-pattern]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Stryker leaves three survivors in the code that builds `aria-describedby` for our text field:

```ts
const ids = [helperId, props['aria-describedby']].filter(Boolean).join(' ');
return <input aria-describedby={ids || undefined} />;
```

My render tests all pass against the mutants. How should I restructure this so they die?
