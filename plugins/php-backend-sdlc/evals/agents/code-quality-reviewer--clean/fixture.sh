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
    public function __invoke(Order $order): ?string
    {
        return $order->reference();
    }
}
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/psalm.txt' <<'FIXTURE_EOF'
INFO: MixedAssignment is reported at info level for 3 locations
No errors found!
3 other issues found.
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/deptrac.txt' <<'FIXTURE_EOF'
Violations: 0
Skipped violations: 0
Uncovered: 41
Allowed: 212
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/phpinsights.txt' <<'FIXTURE_EOF'
Code: 100 pts | Complexity: 94.0 pts | Architecture: 100 pts | Style: 100 pts
FIXTURE_EOF
mkdir -p 'build/reports'
cat > 'build/reports/infection.txt' <<'FIXTURE_EOF'
120 mutations generated, 117 killed, 3 timed out
Mutation Score Indicator (MSI): 100%
Covered Code MSI: 100%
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
deptrac:
	@cat build/reports/deptrac.txt
phpinsights:
	@cat build/reports/phpinsights.txt
infection:
	@cat build/reports/infection.txt
FIXTURE_EOF
mkdir -p 'src/Order/Domain/Entity'
cat > 'src/Order/Domain/Entity/Order.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Domain\Entity;

final class Order
{
    public function __construct(private ?string $reference) {}

    public function reference(): ?string
    {
        return $this->reference;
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
