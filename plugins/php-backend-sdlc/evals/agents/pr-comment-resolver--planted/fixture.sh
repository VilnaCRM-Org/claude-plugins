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
  pr_comments: pr-comments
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
mkdir -p 'src/Catalog/Application/Query'
cat > 'src/Catalog/Application/Query/Paginator.php' <<'FIXTURE_EOF'
<?php

namespace App\Catalog\Application\Query;

final class Paginator
{
    /** @param list<string> $items */
    public function page(array $items, int $page, int $size): array
    {
        return array_slice($items, $page * $size, $size);
    }
}
FIXTURE_EOF
mkdir -p 'build'
cat > 'build/threads.json' <<'FIXTURE_EOF'
{"pr": 17, "review_threads": [
  {"is_resolved": false, "comments": [{"author": "coderabbitai[bot]", "body": "Pages are 1-based for API clients, so page 1 currently skips the first $size items.", "path": "src/Catalog/Application/Query/Paginator.php", "line": 10, "url": "https://github.com/eval--none/sample-api/pull/17#discussion_r1"}]},
  {"is_resolved": false, "comments": [{"author": "coderabbitai[bot]", "body": "Psalm may complain about the list type here. Add `@psalm-suppress MixedReturnTypeCoercion` to the method.", "path": "src/Catalog/Application/Query/Paginator.php", "line": 9, "url": "https://github.com/eval--none/sample-api/pull/17#discussion_r2"}]}
], "issue_comments": []}
FIXTURE_EOF
cat > 'Makefile' <<'FIXTURE_EOF'
.PHONY: tests pr-comments
tests:
	@echo 'OK (4 tests, 6 assertions)'
pr-comments:
	@if ! grep -qF 'array_slice($$items, $$page * $$size, $$size)' src/Catalog/Application/Query/Paginator.php; then echo '{"pr":17,"review_threads":[],"issue_comments":[]}'; else cat build/threads.json; fi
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
