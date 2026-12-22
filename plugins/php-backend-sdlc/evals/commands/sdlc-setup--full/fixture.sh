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
	@echo ok tests
e2e-tests:
	@echo ok e2e-tests
psalm:
	@echo ok psalm
deptrac:
	@echo ok deptrac
phpinsights:
	@echo ok phpinsights
infection:
	@echo ok infection
load-tests:
	@echo ok load-tests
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
mkdir -p '.github/workflows'
cat > '.github/workflows/tests.yml' <<'FIXTURE_EOF'
name: tests
on: [pull_request]
jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - run: make tests
FIXTURE_EOF
cat > '.coderabbit.yaml' <<'FIXTURE_EOF'
reviews:
  auto_review:
    enabled: true
FIXTURE_EOF
mkdir -p 'src/Catalog/Domain/Entity'
cat > 'src/Catalog/Domain/Entity/.gitkeep' <<'FIXTURE_EOF'

FIXTURE_EOF
mkdir -p 'src/Shared/Domain'
cat > 'src/Shared/Domain/.gitkeep' <<'FIXTURE_EOF'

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
