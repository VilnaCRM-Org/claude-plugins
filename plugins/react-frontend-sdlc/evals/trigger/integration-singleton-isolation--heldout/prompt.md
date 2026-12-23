---
tags: [trigger, capability, skill-integration-singleton-isolation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
This test only passes when it runs first:

```ts
it('starts with an empty registry, then registers', async () => {
  expect(registry.all()).toHaveLength(0);
  await import('@/features/auth/register-guards');
  expect(registry.all()).toHaveLength(3);
});
```

`registry` is a module-level instance. Should I just add `jest.resetModules()`?
