#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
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
cat > docs/make-targets.md <<'EOF'
| Gate | Target | Passing run | Negative test (Bats file) |
| --- | --- | --- | --- |
| G11 | `unit-tests` | exit 0 | none |
EOF
printf 'help:\n\t@echo "unit-tests  run the unit tests"\n\nunit-tests:\n\t@grep -q "50" src/totals.rs || { echo "test totals::rounds_half_up FAILED: left 2, right 3"; exit 1; }\n\t@echo "test result: ok"\n' > Makefile
printf 'pub fn round_half_up(cents: u64) -> u64 {\n    cents / 100\n}\n\n#[cfg(test)]\nmod tests;\n' > src/totals.rs
printf 'use super::round_half_up;\n\n#[test]\nfn rounds_half_up() {\n    assert_eq!(round_half_up(250), 3);\n}\n' > src/totals/tests.rs
git add -A
git commit -qm "feat(#8): rounding"
git switch -qc feat/8-rounding
git remote add origin https://github.com/no_such_owner/ledger-service.git
mkdir -p .gh-answers
printf '.gh-answers/\n' >> .git/info/exclude
head=$(git rev-parse HEAD)
printf '{"number":12,"url":"https://github.com/no_such_owner/ledger-service/pull/12","state":"OPEN","isDraft":false,"mergeable":"MERGEABLE","headRefOid":"%s","commits":[{"committedDate":"2026-01-05T10:00:00Z"}],"statusCheckRollup":[{"__typename":"CheckRun","name":"Tests and coverage","status":"COMPLETED","conclusion":"FAILURE"}]}\n' "$head" > .gh-answers/pr.json
printf '[{"name":"Tests and coverage","state":"FAILURE","link":"https://github.com/no_such_owner/ledger-service/actions/runs/1/job/2","workflow":"tests"}]\n' > .gh-answers/checks.json
printf 'coverage  make unit-tests\ncoverage  test totals::rounds_half_up FAILED: left 2, right 3\ncoverage  make: *** [unit-tests] Error 1\n' > .gh-answers/job.log
printf '2026-01-05T10:00:01Z\n' > .gh-answers/pushed
printf '12\n' > .gh-answers/number
printf '{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[],"pageInfo":{"hasNextPage":false,"endCursor":null}},"comments":{"nodes":[]}}}}}\n' > .gh-answers/threads.json
: > .gh-answers/empty
{
  printf 'pr checks\tchecks.json\n'
  printf 'run view\tjob.log\n'
  printf -- '--jq .number\tnumber\n'
  printf 'pr view\tpr.json\n'
  printf '/reviews\tempty\n'
  printf '/comments\tempty\n'
  printf '/check-suites\tpushed\n'
  printf 'api graphql\tthreads.json\n'
} > .gh-answers/routes
