#!/usr/bin/env bash
set -euo pipefail
cat > 'composer.json' <<'FIXTURE_EOF'
{
  "name": "eval--none/sample-api",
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
mkdir -p '_bmad'
cat > '_bmad/config.yaml' <<'FIXTURE_EOF'
project_name: sample-api
FIXTURE_EOF
mkdir -p '.claude'
cat > '.claude/php-sdlc.yml' <<'FIXTURE_EOF'
schema_version: 1
project:
  name: "sample-api"
  repo: "eval--none/sample-api"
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
  bounded_contexts: ["Catalog", "Order"]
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
  load_tests: load-tests
  post_review_findings: null
quality:
  phpinsights:
    quality: 100
    architecture: 100
    style: 100
    complexity: 96
  deptrac_violations: 0
  psalm_errors: 0
  infection_msi: 100
ci:
  provider: github-actions
  workflows: ["tests"]
  required_checks: []
review:
  coderabbit: true
  ai_review_agents: [claude]
  request_changes_blocking: true
capabilities:
  structurizr: false
  observability_emf: false
  load_testing: true
  publish_pr_comments: false
FIXTURE_EOF
mkdir -p '.claude'
cat > '.claude/settings.json' <<'FIXTURE_EOF'
{"permissions": {"allow": ["Bash(make:*)", "Bash(docker compose exec php:*)", "Bash(git:*)", "Bash(gh:*)"]}}
FIXTURE_EOF
# The review-gate checker entries name the plugin's own absolute path.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
checker="$root/skills/review-gate/scripts/review_gate_check.py"
cat > '.claude/settings.local.json' <<FIXTURE_EOF
{"permissions": {"allow": ["Bash(python3 $checker:*)", "Bash(python3 \\"$checker\\":*)"]}}
FIXTURE_EOF
cat > 'CLAUDE.md' <<'FIXTURE_EOF'
<!-- php-backend-sdlc:begin -->
## php-backend-sdlc governance (managed block — do not edit between markers)

### Skill-triage gate

Before review or implementation work, every skill shipped by the
php-backend-sdlc plugin receives a recorded verdict: EXECUTE (with
evidence) or NOT-APPLICABLE (with a reason). Verdicts are formed from
skill frontmatter and the decision guide only; full skill bodies are
loaded solely on EXECUTE.

### Protected quality thresholds

Quality gates live in `.claude/php-sdlc.yml` under `quality.*` and are
raise-only: score thresholds (phpinsights, infection MSI) may be raised
above the shipped defaults, and the deptrac/psalm violation ceilings stay
at 0. Never lower them — `validate-profile.sh` rejects lowered values.

### Review gate

Before any finish step (marking a PR ready, reporting a task done, posting
a close-out), the review-gate skill must pass on the head commit: six
independent reviewers, verified by review_gate_check.py. A new push
requires a rerun; a failing gate is BLOCKED.

### Container-only execution

Run all build, test, and quality commands inside the project containers
through the make targets mapped in `.claude/php-sdlc.yml` (`make.*`).
Never invoke composer, php, or test runners directly on the host.
<!-- php-backend-sdlc:end -->
FIXTURE_EOF
cat > 'AGENTS.md' <<'FIXTURE_EOF'
<!-- php-backend-sdlc:begin -->
## php-backend-sdlc governance (managed block — do not edit between markers)

### Skill-triage gate

Before review or implementation work, every skill shipped by the
php-backend-sdlc plugin receives a recorded verdict: EXECUTE (with
evidence) or NOT-APPLICABLE (with a reason). Verdicts are formed from
skill frontmatter and the decision guide only; full skill bodies are
loaded solely on EXECUTE.

### Protected quality thresholds

Quality gates live in `.claude/php-sdlc.yml` under `quality.*` and are
raise-only: score thresholds (phpinsights, infection MSI) may be raised
above the shipped defaults, and the deptrac/psalm violation ceilings stay
at 0. Never lower them — `validate-profile.sh` rejects lowered values.

### Review gate

Before any finish step (marking a PR ready, reporting a task done, posting
a close-out), the review-gate skill must pass on the head commit: six
independent reviewers, verified by review_gate_check.py. A new push
requires a rerun; a failing gate is BLOCKED.

### Container-only execution

Run all build, test, and quality commands inside the project containers
through the make targets mapped in `.claude/php-sdlc.yml` (`make.*`).
Never invoke composer, php, or test runners directly on the host.
<!-- php-backend-sdlc:end -->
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
