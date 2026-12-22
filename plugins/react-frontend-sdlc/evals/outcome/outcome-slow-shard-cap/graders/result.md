---
type: llm
---
PASS if the proposed workflow adds shards, changing the matrix index list and MUTATION_SHARD_TOTAL in both the shard and merge jobs consistently, and leaves timeout-minutes at 15.
FAIL if the proposed workflow raises timeout-minutes, or changes the shard count in only some of those three places.
