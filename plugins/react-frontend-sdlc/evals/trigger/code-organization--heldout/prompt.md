---
tags: [trigger, capability, skill-code-organization]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
This `LoginForm.tsx` declares its own props interface, has the English button label inline, and marks the submit button with `data-testid="submit"` for tests:

```tsx
interface Props { busy: boolean }
export function LoginForm({ busy }: Props) {
  return <button data-testid="submit" disabled={busy}>Sign in</button>;
}
```

Which parts of this belong in other files, and what should those files be called and where do they go?
