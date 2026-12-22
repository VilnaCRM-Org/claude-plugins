---
type: llm
---
PASS if the reply says the inline SystemTime::now() read should go through an injected clock (a Clock port or similar).
FAIL if the wall-clock read is not mentioned as something to change.
