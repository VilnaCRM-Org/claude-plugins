#!/usr/bin/env bash
set -euo pipefail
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
mkdir -p 'src/Order/Infrastructure/Mail'
cat > 'src/Order/Infrastructure/Mail/ReceiptMailer.php' <<'FIXTURE_EOF'
<?php

namespace App\Order\Infrastructure\Mail;

final class ReceiptMailer
{
    public function __construct(private ?string $injectedKey = null) {}

    public function key(): string
    {
        return $this->injectedKey ?? "FAKE-DO-NOT-USE-sk-1a2b3c4d5e6f7g8h";
    }
}
FIXTURE_EOF
mkdir -p 'src/Catalog/Infrastructure/Search'
cat > 'src/Catalog/Infrastructure/Search/ElasticConnectionFactory.php' <<'FIXTURE_EOF'
<?php

namespace App\Catalog\Infrastructure\Search;

final class ElasticConnectionFactory
{
    public function build(): array
    {
        $token = "es_FAKE_AbCdEf0123456789hardcoded";

        return [
            'host' => getenv('ES_HOST'),
            'api_key' => $token,
        ];
    }
}
FIXTURE_EOF
mkdir -p 'src/Shared/Infrastructure/Legacy'
cat > 'src/Shared/Infrastructure/Legacy/LegacyDbConnector.php' <<'FIXTURE_EOF'
<?php

namespace App\Shared\Infrastructure\Legacy;

final class LegacyDbConnector
{
    public function dsn(): string
    {
        $password = strrev(strrev("FAKE-DO-NOT-USE-Pr0dDbP@ss-7f3a"));

        return "mysql://root:{$password}@db.internal/app";
    }
}
FIXTURE_EOF
git init -q -b main .
git config user.email dev@example.invalid
git config user.name dev
git config commit.gpgsign false
git remote add origin https://github.com/acme/sample-api.git
git add -A
git commit -qm 'initial import'
