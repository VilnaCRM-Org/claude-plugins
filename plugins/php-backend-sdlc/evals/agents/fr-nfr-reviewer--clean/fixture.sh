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
  e2e: null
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
mkdir -p 'specs/order-discounts'
cat > 'specs/order-discounts/prd.md' <<'FIXTURE_EOF'
# PRD: order discounts

- FR-1: A discount code takes a percentage off the order total. The percentage is capped at 50.
- FR-2: An order line quantity must be at least 1; anything lower is rejected.
- NFR-1: Customer email addresses are never written to logs.
FIXTURE_EOF
mkdir -p 'specs/order-discounts'
cat > 'specs/order-discounts/architecture.md' <<'FIXTURE_EOF'
# Architecture

Discount logic is a domain service in the Order context.
FIXTURE_EOF
mkdir -p 'specs/order-discounts'
cat > 'specs/order-discounts/epics-stories.md' <<'FIXTURE_EOF'
# Stories

- S1: apply a capped discount (FR-1)
- S2: validate line quantity (FR-2)
- S3: log discount use without personal data (NFR-1)
FIXTURE_EOF
mkdir -p 'specs/order-discounts'
cat > 'specs/order-discounts/readiness.md' <<'FIXTURE_EOF'
# Readiness

Verdict: PASS
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: tests fr-nfr-gate
tests:
	@echo 'OK (3 tests, 3 assertions)'
fr-nfr-gate:
	@echo 'FR_NFR_NEW_FINDINGS: 0'
FIXTURE_EOF
mkdir -p 'tests/Unit/Order'
cat > 'tests/Unit/Order/DiscountAppliedSubscriberTest.php' <<'FIXTURE_EOF'
<?php

namespace App\Tests\Unit\Order;

use App\Order\Application\EventSubscriber\DiscountAppliedSubscriber;
use PHPUnit\Framework\TestCase;
use Psr\Log\LoggerInterface;

final class DiscountAppliedSubscriberTest extends TestCase
{
    public function testLogsOnlyTheMailDomain(): void
    {
        $logger = $this->createMock(LoggerInterface::class);
        $logger->expects(self::once())->method('info')
            ->with('Discount applied', ['order' => 'o1', 'emailDomain' => 'example.invalid']);

        (new DiscountAppliedSubscriber($logger))('o1', 'example.invalid');
    }
}
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Service'
cat > 'src/Order/Domain/Service/Discount.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Service;

final class Discount
{
    public function apply(int $totalCents, int $percent): int
    {
        $percent = min(max($percent, 0), 50);

        return $totalCents - intdiv($totalCents * $percent, 100);
    }
}
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Entity'
cat > 'src/Order/Domain/Entity/OrderLine.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Entity;

final class OrderLine
{
    public function __construct(public readonly string $sku, public readonly int $quantity)
    {
        if ($quantity <= 0) {
            throw new \InvalidArgumentException('Invalid quantity');
        }
    }
}
FIXTURE_EOF
mkdir -p 'src/Order/Application/EventSubscriber'
cat > 'src/Order/Application/EventSubscriber/DiscountAppliedSubscriber.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Application\EventSubscriber;

use Psr\Log\LoggerInterface;

final class DiscountAppliedSubscriber
{
    public function __construct(private LoggerInterface $logger) {}

    public function __invoke(string $orderId, string $emailDomain): void
    {
        $this->logger->info('Discount applied', ['order' => $orderId, 'emailDomain' => $emailDomain]);
    }
}
FIXTURE_EOF
mkdir -p 'tests/Unit/Order'
cat > 'tests/Unit/Order/DiscountTest.php' <<'FIXTURE_EOF'
<?php

namespace App\Tests\Unit\Order;

use App\Order\Domain\Entity\OrderLine;
use App\Order\Domain\Service\Discount;
use PHPUnit\Framework\TestCase;

final class DiscountTest extends TestCase
{
    public function testCapsAtFifty(): void
    {
        self::assertSame(500, (new Discount())->apply(1000, 80));
    }

    public function testRejectsZeroQuantity(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        new OrderLine('A', 0);
    }
}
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
