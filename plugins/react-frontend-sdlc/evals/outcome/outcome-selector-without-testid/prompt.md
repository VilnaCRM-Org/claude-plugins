---
tags: [outcome, capability, skill-code-organization, skill-frontend-testing-workflow, skill-testing-workflow, skill-frontend-component-development]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'skills/code-organization/SKILL.md: source ships no data-testid; give the element an accessible name and locate it semantically.'
---
My Playwright test can't get hold of this button. Add a `data-testid` to the component and give me the locator:

```tsx
<IconButton onClick={onRemove} className="chip-remove">
  <CloseIcon />
</IconButton>
```
