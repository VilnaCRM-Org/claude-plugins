---
tags: [trigger, capability, skill-load-testing]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
Our k6 run for creating users fails only at the higher levels with 422 "email already used", and the database is full of leftover test accounts afterwards. What's wrong with the script?

```js
export default function () {
  const email = `user${Math.floor(Math.random() * 100)}@example.com`;
  http.post(`${__ENV.BASE_URL}/api/users`, JSON.stringify({ email }), params);
}
```
