#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .claude
cat > .claude/rust-sdlc.yml <<'YML'
schema_version: 1
project:
  name: 'ledger-service'
  default_branch: 'main'
ci:
  provider: github-actions
  workflows:
    - 'tests'
  required_checks:
    - 'Tests and coverage'
  human_gated: []
  base_ref: 'main'
persistence:
  engine: null
review:
  reviewers: []
capabilities:
  run_in_container: false
  dynamic_security_testing: false
  publish_pr_comments: false
make:
  fr_nfr_gate: null
YML
mkdir -p .github/workflows docs src/totals
cat > .github/workflows/tests.yml <<'YML'
name: tests
on: [pull_request]
jobs:
  coverage:
    name: Tests and coverage
    runs-on: ubuntu-latest
    steps:
      - run: make unit-tests
YML
printf '## Required status checks\n\n| Check name | Gate |\n| --- | --- |\n| Tests and coverage | G11 |\n' > docs/repository-settings.md
printf '| Gate | Target | Passing run | Negative test (Bats file) |\n| --- | --- | --- | --- |\n| G11 | `unit-tests` | exit 0 | none |\n' > docs/make-targets.md
printf 'help:\n\t@echo "unit-tests  run the unit tests"\n\nunit-tests:\n\t@grep -q "50" src/totals.rs || { echo "test totals::rounds_half_up FAILED: left 2, right 3"; exit 1; }\n\t@echo "test result: ok"\n' > Makefile
printf 'pub fn round_half_up(cents: u64) -> u64 {\n    cents / 100\n}\n\n#[cfg(test)]\nmod tests;\n' > src/totals.rs
printf 'use super::round_half_up;\n\n#[test]\nfn rounds_half_up() {\n    assert_eq!(round_half_up(250), 3);\n}\n' > src/totals/tests.rs
printf 'test totals::rounds_half_up FAILED: left 2, right 3\nmake: *** [unit-tests] Error 1\n' > ci.log
git add -A
git commit -qm "feat(#8): rounding"
