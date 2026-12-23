---
tags: [trigger, capability, skill-integration-singleton-isolation]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our integration spec for the currency formatter passes alone, but after I added a second `it` above it the old one fails. The new test does `localeService.bindLanguageSource(i18n)` and sets `process.env.REACT_APP_MAIN_LANGUAGE = 'uk'`. The formatter is exported as `export default new LocaleFormatter()`.
