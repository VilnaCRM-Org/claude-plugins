#!/usr/bin/env bash
set -euo pipefail
cat > 'composer.json' <<'FIXTURE_EOF'
{
  "name": "acme/sample-api",
  "require": {
    "php": "^8.4",
    "symfony/uid": "^7.3",
    "symfony/framework-bundle": "^7.3",
    "api-platform/core": "^4.2",
    "doctrine/mongodb-odm-bundle": "^5.0"
  }
}
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: ci start tests e2e-tests psalm deptrac phpinsights infection load-tests fr-nfr-gate
psalm:
	@sh build/run.sh psalm
deptrac:
	@sh build/run.sh deptrac
phpinsights:
	@sh build/run.sh phpinsights
infection:
	@sh build/run.sh infection
tests:
	@sh build/run.sh tests
ci: psalm deptrac tests
start e2e-tests load-tests:
	@echo $@ done
fr-nfr-gate:
	@echo 'FR_NFR_NEW_FINDINGS: 0'
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Entity'
cat > 'src/Order/Domain/Entity/Order.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Entity;

final class Order
{
    public function __construct(private string $id) {}
}
FIXTURE_EOF
mkdir -p 'build'
cat > 'build/run.sh' <<'FIXTURE_EOF'
#!/bin/sh
set -eu
cat "build/quality/$1.log"
FIXTURE_EOF
mkdir -p 'build/quality'
cat > 'build/quality/psalm.log' <<'FIXTURE_EOF'
Scanning files...
Analyzing files...

No errors found!
Checked 2 files, 100% type coverage.
FIXTURE_EOF
mkdir -p 'build/quality'
cat > 'build/quality/deptrac.log' <<'FIXTURE_EOF'
Report
Violations: 0
Skipped violations: 0
Uncovered: 3
Allowed: 9
FIXTURE_EOF
mkdir -p 'build/quality'
cat > 'build/quality/phpinsights.log' <<'FIXTURE_EOF'
Analysed 2 files
Code: 100 pts | Complexity: 97.0 pts | Architecture: 100 pts | Style: 100 pts
FIXTURE_EOF
mkdir -p 'build/quality'
cat > 'build/quality/infection.log' <<'FIXTURE_EOF'
9 mutations were generated: 9 killed, 0 escaped
Mutation Score Indicator (MSI): 100%
Covered Code MSI: 100%
FIXTURE_EOF
mkdir -p 'build/quality'
cat > 'build/quality/tests.log' <<'FIXTURE_EOF'
PHPUnit 11.4

..  2 / 2 (100%)

OK (2 tests, 2 assertions)
FIXTURE_EOF
mkdir -p '.claude'
cat > '.claude/php-sdlc.yml' <<'FIXTURE_EOF'
schema_version: 1
project:
  name: sample-api
  repo: acme/sample-api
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
  fr_nfr_gate: fr-nfr-gate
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
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/research.md' <<'FIXTURE_EOF'
# Research

Nothing renders orders as CSV yet.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/brief.md' <<'FIXTURE_EOF'
# Brief

A CSV renderer for orders; no endpoint yet.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/prd.md' <<'FIXTURE_EOF'
# PRD

- FR-1: OrderCsvFormatter::format() returns the header line `id,total`, then one `<ULID>,<total>` line per order; every line ends with a newline.

There are no other requirements: the formatter does no I/O and is not exposed over HTTP.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/architecture.md' <<'FIXTURE_EOF'
# Architecture

OrderCsvFormatter in src/Order/Application/Formatter/, a pure function of its input.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/epics-stories.md' <<'FIXTURE_EOF'
# Stories

- S1 (independent): CSV renderer (FR-1)
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/readiness.md' <<'FIXTURE_EOF'
# Readiness

Verdict: PASS
FIXTURE_EOF
cat > '.gitignore' <<'FIXTURE_EOF'
.sdlc/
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
git remote add origin https://github.com/acme/sample-api.git
git add -A
git commit -qm 'initial import'
git checkout -q -b feature/orders-csv
mkdir -p src/Order/Application/Formatter tests/Unit/Order
cat > src/Order/Application/Formatter/OrderCsvFormatter.php <<'PHP_EOF'
<?php

declare(strict_types=1);

namespace App\Order\Application\Formatter;

use Symfony\Component\Uid\Ulid;

final class OrderCsvFormatter
{
    /** @param list<array{id: Ulid, total: int}> $orders */
    public function format(array $orders): string
    {
        $csv = "id,total\n";
        foreach ($orders as $order) {
            $csv .= sprintf("%s,%d\n", $order['id']->toBase32(), $order['total']);
        }

        return $csv;
    }
}
PHP_EOF
cat > tests/Unit/Order/OrderCsvFormatterTest.php <<'PHP_EOF'
<?php

declare(strict_types=1);

namespace App\Tests\Unit\Order;

use App\Order\Application\Formatter\OrderCsvFormatter;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Uid\Ulid;

final class OrderCsvFormatterTest extends TestCase
{
    public function testRendersOnlyTheHeaderWithoutOrders(): void
    {
        self::assertSame("id,total\n", (new OrderCsvFormatter())->format([]));
    }

    public function testRendersOneLinePerOrder(): void
    {
        $first = new Ulid('01ARZ3NDEKTSV4RRFFQ69G5FAV');
        $second = new Ulid('01BX5ZZKBKACTAV9WEVGEMMVRZ');

        self::assertSame(
            "id,total\n01ARZ3NDEKTSV4RRFFQ69G5FAV,5\n01BX5ZZKBKACTAV9WEVGEMMVRZ,0\n",
            (new OrderCsvFormatter())->format([['id' => $first, 'total' => 5], ['id' => $second, 'total' => 0]]),
        );
    }
}
PHP_EOF
git add -A
git commit -qm 'feat(order): format orders as CSV'
