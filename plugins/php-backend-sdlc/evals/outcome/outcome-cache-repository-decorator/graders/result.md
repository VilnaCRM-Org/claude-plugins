---
type: llm
---
PASS if the cache entry is invalidated by a domain event subscriber reacting to ProductPriceChanged (or another product domain event).
FAIL if the invalidation happens inside the repository's save/update method, inside the command handler, or if freshness relies only on a TTL.
