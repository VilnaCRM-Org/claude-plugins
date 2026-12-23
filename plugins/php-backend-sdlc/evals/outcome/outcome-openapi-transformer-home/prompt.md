---
tags: [outcome, capability, skill-openapi-development]
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
expected_outcome: 'New spec transformations go in Transformer/; no Augmenter/, Enricher/ or Helper/ directories (skills/openapi-development/SKILL.md).'
---
Every response in our generated OpenAPI spec should document an `X-RateLimit-Remaining` header. We customise the spec in src/Shared/Application/OpenApi/, which has Builder/, Factory/, Transformer/ and ValueObject/. I was going to create OpenApi/Augmenter/RateLimitHeaderAugmenter.php. Sketch the class for me in your reply.
