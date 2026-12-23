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
cat > 'deptrac.yaml' <<'FIXTURE_EOF'
deptrac:
  paths: [./src]
  layers:
    - name: Domain
      collectors: [{type: directory, value: src/.*/Domain/.*}]
    - name: Framework
      collectors: [{type: classLike, value: ^Symfony\\.*}]
  ruleset:
    Domain: ~
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: deptrac ci
deptrac:
	@if grep -rn 'use Symfony' src/*/Domain; then echo 'Violations: Domain must not depend on Framework'; exit 1; else echo 'Violations: 0'; fi
ci: deptrac
	@echo 'ci OK'
FIXTURE_EOF
mkdir -p 'src/Catalog/Domain/Entity'
cat > 'src/Catalog/Domain/Entity/Product.php' <<'FIXTURE_EOF'
<?php

namespace App\Catalog\Domain\Entity;

use Symfony\Component\Validator\Constraints as Assert;

final class Product
{
    #[Assert\NotBlank]
    #[Assert\Length(max: 120)]
    private string $name = '';

    #[Assert\Positive]
    private int $priceCents = 1;
}
FIXTURE_EOF
mkdir -p 'config/packages'
cat > 'config/packages/validator.yaml' <<'FIXTURE_EOF'
framework:
  validation:
    mapping:
      paths: ['%kernel.project_dir%/config/validator']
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
