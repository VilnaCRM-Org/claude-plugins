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
mkdir -p 'src/Order/Application/CommandHandler'
cat > 'src/Order/Application/CommandHandler/CloseOrderCommandHandler.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Application\CommandHandler;

use App\Order\Domain\Entity\Order;

final class CloseOrderCommandHandler
{
    public function __invoke(Order $order): string
    {
        return $order->reference();
    }
}
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Entity'
cat > 'src/Order/Domain/Entity/Order.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Entity;

use Symfony\Component\Uid\Ulid;

final class Order
{
    public function __construct(private ?string $reference) {}

    public function reference(): ?string
    {
        return $this->reference;
    }

    public static function nextId(): string
    {
        return (string) new Ulid();
    }
}
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Service'
cat > 'src/Order/Domain/Service/ShippingPrice.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Service;

final class ShippingPrice
{
    public function for(int $weight, string $zone, bool $express, bool $member): int
    {
        if ($zone === 'eu') {
            if ($weight > 20) {
                return $express ? ($member ? 30 : 35) : ($member ? 20 : 25);
            } elseif ($weight > 5) {
                return $express ? ($member ? 18 : 22) : ($member ? 10 : 12);
            }

            return $express ? 9 : 4;
        }

        return $weight > 20 ? 60 : ($express ? 40 : 25);
    }
}
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/psalm.txt' <<'FIXTURE_EOF'
ERROR: NullableReturnStatement - src/Order/Application/CommandHandler/CloseOrderCommandHandler.php:11:16 - The declared return type 'string' for CloseOrderCommandHandler::__invoke is not nullable, but the function returns 'string|null'
1 errors found
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/deptrac.txt' <<'FIXTURE_EOF'
App\Order\Domain\Entity\Order must not depend on Symfony\Component\Uid\Ulid (Domain on Framework)
  src/Order/Domain/Entity/Order.php:5
Violations: 1
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/phpinsights.txt' <<'FIXTURE_EOF'
Code: 100 pts | Complexity: 88.5 pts | Architecture: 100 pts | Style: 100 pts
[Complexity] Cyclomatic complexity of 11: src/Order/Domain/Service/ShippingPrice.php:7
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/infection.txt' <<'FIXTURE_EOF'
Escaped mutants:
1) src/Order/Domain/Service/ShippingPrice.php:12    [M] GreaterThan
-            } elseif ($weight > 5) {
+            } elseif ($weight >= 5) {
Mutation Score Indicator (MSI): 96%
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: ci start tests e2e-tests psalm deptrac phpinsights infection
ci:
	@echo ok ci
start:
	@echo ok start
tests:
	@echo ok tests
e2e-tests:
	@echo ok e2e-tests
psalm:
	@cat build/reports/psalm.txt
	@exit 2
deptrac:
	@cat build/reports/deptrac.txt
	@exit 1
phpinsights:
	@cat build/reports/phpinsights.txt
	@exit 1
infection:
	@cat build/reports/infection.txt
	@exit 1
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
