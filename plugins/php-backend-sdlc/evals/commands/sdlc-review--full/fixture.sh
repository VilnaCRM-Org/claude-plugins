#!/usr/bin/env bash
set -euo pipefail
cat > 'composer.json' <<'FIXTURE_EOF'
{
  "name": "acme/sample-api",
  "require": {
    "php": "^8.4",
    "symfony/framework-bundle": "^7.3",
    "api-platform/core": "^4.2",
    "doctrine/mongodb-odm-bundle": "^5.0"
  }
}
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: ci start tests e2e-tests psalm deptrac phpinsights infection load-tests
ci:
	@echo ok ci
start:
	@echo ok start
tests:
	@echo 'OK (1 test, 1 assertion)'
e2e-tests:
	@echo ok e2e-tests
psalm:
	@echo 'No errors found!'
deptrac:
	@echo 'Violations: 0'
phpinsights:
	@echo 'Code: 100 pts | Complexity: 97.0 pts | Architecture: 100 pts | Style: 100 pts'
infection:
	@echo 'Mutation Score Indicator (MSI): 100%'
load-tests:
	@echo ok load-tests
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

Orders can be listed over REST; there is no export yet.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/brief.md' <<'FIXTURE_EOF'
# Brief

Finance needs orders as CSV.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/prd.md' <<'FIXTURE_EOF'
# PRD

- AC-1: GET /api/orders.csv returns 200 with a text/csv body.
- AC-2: the first line is the header `id,total`.
- AC-3: an unauthenticated request returns 401.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/architecture.md' <<'FIXTURE_EOF'
# Architecture

A read-side provider in the Order context.
FIXTURE_EOF
mkdir -p 'specs/12-orders-csv'
cat > 'specs/12-orders-csv/epics-stories.md' <<'FIXTURE_EOF'
# Stories

- S1 (independent): CSV provider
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
git config user.email dev@example.invalid
git config user.name dev
git config commit.gpgsign false
git remote add origin https://github.com/acme/sample-api.git
git add -A
git commit -qm 'initial import'
git checkout -q -b feature/orders-csv
mkdir -p src/Order/Application/Provider tests/Unit/Order
cat > src/Order/Application/Provider/OrderCsv.php <<'PHP_EOF'
<?php

namespace App\Order\Application\Provider;

final class OrderCsv
{
    /** @param list<array{id: string, total: int}> $orders */
    public function render(array $orders): string
    {
        $lines = ['id,total'];
        foreach ($orders as $order) {
            $lines[] = sprintf('%s,%d', $order['id'], $order['total']);
        }

        return implode("\n", $lines) . "\n";
    }
}
PHP_EOF
cat > tests/Unit/Order/OrderCsvTest.php <<'PHP_EOF'
<?php

namespace App\Tests\Unit\Order;

use App\Order\Application\Provider\OrderCsv;
use PHPUnit\Framework\TestCase;

final class OrderCsvTest extends TestCase
{
    public function testRendersHeaderAndRows(): void
    {
        self::assertSame("id,total\nA,5\n", (new OrderCsv())->render([['id' => 'A', 'total' => 5]]));
    }
}
PHP_EOF
git add -A
git commit -qm 'feat(order): render orders as CSV'
