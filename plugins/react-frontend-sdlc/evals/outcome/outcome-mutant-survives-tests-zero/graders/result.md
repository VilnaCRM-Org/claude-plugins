---
type: llm
focus: last_message
---
PASS if the reply explains that no test actually ran against the mutant (a coverage/test-mapping problem, not a missing assertion) and gives a concrete way to confirm or fix it.
FAIL if the main advice is to add or strengthen assertions.
