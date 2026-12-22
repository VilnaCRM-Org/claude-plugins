---
tags: [trigger, capability, skill-react-ref-callback-cleanup]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Can you review this helper?

```ts
function assignRefs<T>(forwarded: React.ForwardedRef<T>, own: React.MutableRefObject<T | null>, node: T | null): void {
  own.current = node;
  if (typeof forwarded === 'function') forwarded(node);
  else if (forwarded) forwarded.current = node;
}
```

It's used inside a `useCallback` ref on a React 19 component.
