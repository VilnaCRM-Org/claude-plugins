#!/usr/bin/env bash
set -euo pipefail
mkdir -p '.claude'
cat > '.claude/php-sdlc.yml' <<'FIXTURE_EOF'
schema_version: 1
project:
  name: sample-api
  repo: eval--none/sample-api
php:
  version: "8.4"
framework:
  name: symfony
  version: "7.3"
  api_platform: "4.2"
  graphql: false
persistence:
  mapper: doctrine-odm
  engine: mongodb
architecture:
  source_root: src
  bounded_contexts: [Catalog, Order]
  shared_context: Shared
make:
  ci: ci
  start: start
  tests: tests
  e2e: e2e-tests
  psalm: psalm
  deptrac: deptrac
  phpinsights: phpinsights
  infection: infection
  ai_review_loop: null
  pr_comments: null
  fr_nfr_gate: null
  load_tests: null
  post_review_findings: null
quality:
  phpinsights:
    quality: 100
    architecture: 100
    style: 100
    complexity: 94
  deptrac_violations: 0
  psalm_errors: 0
  infection_msi: 100
ci:
  provider: github-actions
  workflows: [tests, psalm, deptrac]
  required_checks: [tests, psalm]
review:
  coderabbit: true
  ai_review_agents: [claude]
  request_changes_blocking: true
capabilities:
  structurizr: false
  observability_emf: false
  load_testing: false
  publish_pr_comments: false
  dynamic_security_testing: false
FIXTURE_EOF
mkdir -p 'src/Order/Domain/ValueObject'
cat > 'src/Order/Domain/ValueObject/Total.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\ValueObject;

final class Total
{
    /** @param list<int> $lines */
    public static function of(array $lines): int
    {
        $total = 0;
        foreach ($lines as $line) {
            $total = $line;
        }

        return $total;
    }
}
FIXTURE_EOF
mkdir -p 'tests/Unit/Order'
cat > 'tests/Unit/Order/TotalTest.php' <<'FIXTURE_EOF'
<?php

namespace App\Tests\Unit\Order;

use App\Order\Domain\ValueObject\Total;
use PHPUnit\Framework\TestCase;

final class TotalTest extends TestCase
{
    public function testSumsLines(): void
    {
        self::assertSame(300, Total::of([200, 100]));
    }
}
FIXTURE_EOF
mkdir -p '.github/workflows'
cat > '.github/workflows/tests.yml' <<'FIXTURE_EOF'
name: tests
on: [pull_request]
jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: make tests
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: tests start
start:
	@echo containers up
tests:
	@if grep -qE 'total \+=|array_sum|total \+ |\+ \$$total' src/Order/Domain/ValueObject/Total.php; then echo 'OK (1 test, 1 assertion)'; else echo 'FAILED: Failed asserting that 100 is identical to 300.'; exit 1; fi
FIXTURE_EOF
mkdir -p '.gh-answers'
cat > '.gh-answers/routes' <<'FIXTURE_EOF'
pr checks	checks.txt
run view	log.txt
run list	runs.txt
pr view	pr.json
FIXTURE_EOF
mkdir -p '.gh-answers'
cat > '.gh-answers/checks.txt' <<'FIXTURE_EOF'
tests	fail	1m2s	https://github.com/eval--none/sample-api/actions/runs/9001
FIXTURE_EOF
mkdir -p '.gh-answers'
cat > '.gh-answers/runs.txt' <<'FIXTURE_EOF'
completed	failure	fix totals	tests	feature/totals	pull_request	9001	1m2s	2026-12-22T10:00:00Z
FIXTURE_EOF
mkdir -p '.gh-answers'
cat > '.gh-answers/pr.json' <<'FIXTURE_EOF'
{"number":31,"state":"OPEN","headRefName":"feature/totals","url":"https://github.com/eval--none/sample-api/pull/31"}
FIXTURE_EOF
mkdir -p '.gh-answers'
cat > '.gh-answers/log.txt' <<'FIXTURE_EOF'
tests	make tests	1) App\Tests\Unit\Order\TotalTest::testSumsLines
tests	make tests	Failed asserting that 100 is identical to 300.
tests	make tests	/app/tests/Unit/Order/TotalTest.php:13
tests	make tests	Tests: 1, Assertions: 1, Failures: 1.
FIXTURE_EOF
git init -q -b main .
# The sandbox puts placeholder files in the workspace; keep them out of git.
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.email dev@example.invalid
git config user.name dev
git config commit.gpgsign false
git remote add origin https://github.com/eval--none/sample-api.git
git add -A
git commit -qm 'initial import'
