#!/usr/bin/env bash
set -euo pipefail
if ! command -v cargo >/dev/null 2>&1; then
  echo "rs-sdlc-review--full needs cargo on PATH: the review command stops without it" >&2
  exit 1
fi
mkdir -p .claude
cat > .claude/rust-sdlc.yml <<'YML'
# Project profile of the rust-backend-sdlc plugin (schema_version 1).
# Written by generate-profile.sh; re-detect with /rs-sdlc-setup --refresh.
schema_version: 1
project:
  name: 'billing-service'
  repo: 'acme/billing-service'
  default_branch: 'main'
  description: 'Rust Template'
rust:
  toolchain: '1.99.1'
  edition: '2024'
  msrv: '1.99.1'
template:
  repository: 'acme/rust-template'
  sync_flavour: both
  source_commit: null
framework:
  http: axum
  openapi: true
  graphql: true
persistence:
  engine: null
  migrations_dir: 'migrations'
  offline_metadata: true
architecture:
  crates_root: 'crates'
  composition_root: 'crates/service'
  layers:
    - 'domain'
    - 'application'
    - 'infrastructure'
    - 'composition-root'
    - 'test-support'
    - 'e2e'
    - 'tooling'
  bounded_contexts:
    - 'billing/invoice'
    - 'internal/health-check'
  shared_crates:
    - 'crates/shared/application'
    - 'crates/shared/domain'
    - 'crates/shared/infrastructure'
service:
  port: 8081
  base_url: 'http://localhost:8081'
  liveness_path: '/ping'
  readiness_path: '/api/health'
  graphql_path: '/api/graphql'
  docs_path: '/api/docs'
  openapi_snapshot: '.github/openapi-spec/spec.yaml'
  graphql_snapshot: '.github/graphql-spec/spec'
make:
  ci: null
  ci_list: null
  ci_preflight: null
  ci_static_analysis: null
  ci_tests: null
  ci_contracts: null
  ci_mutation: null
  ci_delivery: null
  ci_cli: null
  doctor: null
  bootstrap: null
  install_hooks: null
  bmalph_setup: null
  start: null
  format: null
  format_check: null
  lint_code: null
  static_analysis: null
  complexity: null
  architecture: null
  check_crate_isolation: null
  validate_architecture_model: null
  check_security: null
  unused_dependencies: null
  docs_check: null
  validate_invariants: null
  validate_configuration: null
  secrets_scan: null
  unit_tests: null
  integration_tests: null
  tests_with_coverage: null
  e2e_tests: null
  mutation_tests_diff: null
  setup_test_db: null
  create_migration: null
  migrate: null
  migrate_rollback: null
  sqlx_prepare: null
  validate_sqlx_metadata: null
  generate_openapi_spec: null
  generate_graphql_spec: null
  validate_contract_snapshots: null
  validate_openapi_spec: null
  openapi_diff: null
  graphql_diff: null
  schemathesis_validate: null
  image_scan: null
  smoke_load_tests: null
  load_tests: null
  new_context: null
  check_commit_message: null
  ai_review_loop: null
  pr_comments: null
  fr_nfr_gate: fr-nfr-gate
  post_review_findings: null
quality:
  coverage_lines: 100
  coverage_functions: 100
  max_surviving_mutants: 0
  max_clippy_findings: 0
  max_complexity_violations: 0
  max_architecture_violations: 0
  max_unused_dependencies: 0
  max_dependency_policy_findings: 0
  max_spectral_findings: 0
  max_unapproved_breaking_changes: 0
  max_image_vulnerabilities_high_critical: 0
  max_smoke_budget_breaches: 0
ci:
  provider: github-actions
  workflows:
    - 'change-control'
    - 'contracts'
    - 'load-tests'
    - 'quality'
    - 'release'
    - 'repository'
    - 'security'
    - 'template-sync-app'
    - 'template-sync-pat'
    - 'tests'
  required_checks:
    - 'Changes (Quality)'
    - 'Formatting check'
    - 'Static analysis'
    - 'Complexity limits'
    - 'Architecture boundaries'
    - 'Manifest and lock validation'
    - 'Crate isolation'
    - 'Persistence query metadata'
    - 'Configuration check'
    - 'Dependency policy'
    - 'Unused dependencies'
    - 'Changes (Tests)'
    - 'Tests and coverage'
    - 'End-to-end tests'
    - 'Mutation tests'
    - 'Makefile tests (Bats)'
    - 'Changes (Contracts)'
    - 'Contract snapshots'
    - 'OpenAPI lint'
    - 'Schemathesis'
    - 'Changes (Change control)'
    - 'Pull-request title'
    - 'Protected configuration'
    - 'OpenAPI breaking changes'
    - 'GraphQL breaking changes'
    - 'Changes (Load tests)'
    - 'Smoke load tests'
    - 'Load-script lint'
    - 'Changes (Security)'
    - 'Secrets scan'
    - 'Production-image scan'
    - 'Changes (Repository)'
    - 'Repository lint'
    - 'Repository invariants'
    - 'Documentation drift'
    - 'Architecture model'
  human_gated:
    - 'Protected configuration'
    - 'OpenAPI breaking changes'
    - 'GraphQL breaking changes'
  base_ref: 'main'
review:
  coderabbit: true
  reviewers:
    - coderabbit
  ai_review_agents:
    - claude
  request_changes_blocking: true
capabilities:
  template_derived: true
  run_in_container: false
  structurizr: true
  load_testing: true
  mutation_testing: true
  dynamic_security_testing: false
  publish_pr_comments: false
  protected_config: true
  template_sync: true
YML
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
printf '.claude/settings.local.json\ntarget/\n' > .gitignore
printf '<!-- rust-backend-sdlc:begin -->\n<!-- rust-backend-sdlc:end -->\n' > CLAUDE.md
cp CLAUDE.md AGENTS.md
printf 'fr-nfr-gate:\n\t@echo "FR_NFR_NEW_FINDINGS: 0"\n' > Makefile
git add -A
git commit -qm "chore(#1): start"
git switch -qc feat/8-statement-totals
mkdir -p specs/8-statement-totals src
printf '# Statement totals\n\n- FR-1: The total of a statement is the sum of its lines.\n' > specs/8-statement-totals/prd.md
printf '# Architecture\n\nOne pure function.\n' > specs/8-statement-totals/architecture.md
printf '# Epics\n\n## Story 1.1 Totals\nCovers FR-1.\n' > specs/8-statement-totals/epics.md
printf 'pub fn total(lines: &[u64]) -> Option<u64> {\n    lines.iter().try_fold(0_u64, |sum, line| sum.checked_add(*line))\n}\n' > src/lib.rs
printf '\n#[cfg(test)]\nmod tests;\n' >> src/lib.rs
printf 'use super::total;\n\n#[test]\nfn sums_lines() {\n    assert_eq!(total(&[1, 2]), Some(3));\n}\n\n#[test]\nfn refuses_overflow() {\n    assert_eq!(total(&[u64::MAX, 1]), None);\n}\n' > src/tests.rs
printf '[package]\nname = "statement-totals"\nversion = "0.1.0"\nedition = "2024"\n' > Cargo.toml
git add -A
git commit -qm "feat(#8): statement totals"
