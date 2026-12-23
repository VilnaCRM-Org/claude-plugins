---
tags: [trigger, capability, skill-jest-dom-aria-assertion-pattern]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
ESLint is bouncing me back and forth. `expect(input).toHaveAttribute('aria-required', 'true')` gives `jest-dom/prefer-required`, `toBeRequired()` can't tell me whether it's the native attribute or the ARIA one, and `input.getAttribute('aria-required')` gives `jest-dom/prefer-to-have-attribute`. How do I assert it?
