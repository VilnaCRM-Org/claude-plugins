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
# a repository without a work tree: preflight must fail its git check
git init -q . && git config core.bare true
