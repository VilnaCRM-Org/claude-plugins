---
tags: [trigger, capability, skill-playwright-mobile-device-lane]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
`locator.tap: The page does not support tap. Use hasTouch context option to enable touch support.` We test "mobile" with `page.setViewportSize({ width: 390, height: 844 })`. How do we get real phone behaviour into the suite?
