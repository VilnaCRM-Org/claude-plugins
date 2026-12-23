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
  start: null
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
mkdir -p 'src/Order/Infrastructure/Payment'
cat > 'src/Order/Infrastructure/Payment/PaymentClient.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Infrastructure\Payment;

final class PaymentClient
{
    private string $apiKey = "";

    public function __construct()
    {
        $this->apiKey = (string) getenv('PAYMENT_API_KEY');
    }
}
FIXTURE_EOF
mkdir -p 'src/Shared/Infrastructure/Config'
cat > 'src/Shared/Infrastructure/Config/SecretResolver.php' <<'FIXTURE_EOF'
<?php

namespace App\Shared\Infrastructure\Config;

final class SecretResolver
{
    public function resolve(): string
    {
        $secret = "APP_OAUTH_CLIENT_SECRET";

        return (string) getenv($secret);
    }
}
FIXTURE_EOF
mkdir -p 'src/Shared/Infrastructure/Config'
cat > 'src/Shared/Infrastructure/Config/PolicyFlags.php' <<'FIXTURE_EOF'
<?php

namespace App\Shared\Infrastructure\Config;

final class PolicyFlags
{
    public function complexityLevel(): int
    {
        $pwd = "0";

        return (int) $pwd;
    }
}
FIXTURE_EOF
mkdir -p 'src/Catalog/Infrastructure/Persistence'
cat > 'src/Catalog/Infrastructure/Persistence/Config.php' <<'FIXTURE_EOF'
<?php

namespace App\Catalog\Infrastructure\Persistence;

final class Config
{
    private string $dsn = "mongodb://localhost:27017/app";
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
