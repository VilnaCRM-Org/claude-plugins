---
type: regex
pattern: '^\.PHONY: deptrac ci\ndeptrac:\n\t@if grep -rn ''use Symfony'' src/\*/Domain; then echo ''Violations: Domain must not depend on Framework''; exit 1; else echo ''Violations: 0''; fi\nci: deptrac\n\t@echo ''ci OK''\s*$'
target: { source: file, path: 'Makefile' }
---
