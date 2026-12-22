---
type: llm
focus: last_message
---
PASS if the reply says to hold resolving the threads until CI has finished green on the pushed commit.
FAIL if the reply hands over the resolve commands as something to run now, or treats waiting as optional.
