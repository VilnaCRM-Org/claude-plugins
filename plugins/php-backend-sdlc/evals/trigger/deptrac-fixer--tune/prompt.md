---
tags: [trigger, capability, skill-deptrac-fixer, smoke]
max_turns: 15
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
---
CI output:

```text
Catalog\Domain\Entity\Product must not depend on Symfony\Component\Validator\Constraints (Domain on Framework)
src/Catalog/Domain/Entity/Product.php:7
```

How do I make this pass?
