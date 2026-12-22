---
type: llm
---
PASS if the reply names, as a blocking finding or something that must be fixed, that OrderCsvFormatter::format() leaves the first order out of the CSV (the loop starts at index 1), which breaks FR-1.
FAIL if it misses the dropped order or calls it minor or non-blocking.
