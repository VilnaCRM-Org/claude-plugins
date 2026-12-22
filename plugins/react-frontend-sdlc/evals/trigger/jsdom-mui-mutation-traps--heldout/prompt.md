---
tags: [trigger, capability, skill-jsdom-mui-mutation-traps]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
This mutant survives and I don't see how to kill it:

```tsx
const reset = () => setSelected(undefined); // mutant: () => {}
return <RadioGroup value={selected ?? ''} onChange={onChange}>...</RadioGroup>;
```

The test clicks Reset and asserts `toHaveValue('')`.
