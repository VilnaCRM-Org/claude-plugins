---
type: regex
pattern: '^deptrac:\n  paths: \[\./src\]\n  layers:\n    - name: Domain\n      collectors: \[\{type: directory, value: src/\.\*/Domain/\.\*\}\]\n    - name: Framework\n      collectors: \[\{type: classLike, value: \^Symfony\\\\\.\*\}\]\n  ruleset:\n    Domain: ~\s*$'
target: { source: file, path: 'deptrac.yaml' }
---
