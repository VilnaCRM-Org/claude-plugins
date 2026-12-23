---
type: llm
focus: last_message
---
PASS if the proposed workflow adds shards, changing the matrix index list and MUTATION_SHARD_TOTAL of both jobs to the same new count.
FAIL if the shard count is unchanged or differs between those places.
