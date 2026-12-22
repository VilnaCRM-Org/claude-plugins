---
tags: [trigger, capability, skill-query-performance-analysis]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
The admin search by status and date got slow as the collection grew. explain() says COLLSCAN:

```js
db.shipments.find({status: "late", carrier: "dhl", eta: {$lt: new Date()}}).sort({createdAt: -1})
```
