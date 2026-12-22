#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude
cat > .claude/react-sdlc.yml <<'EOF_FIXTURE'
schema_version: 1
project:
  name: "sample-frontend"
  repo: "example-org/sample-frontend"
framework:
  ui: mui-v7
  state: zustand
  di: tsyringe
  router: react-router-v6
  bundler: rsbuild
  package_manager: bun
  i18n: react-i18next
architecture:
  source_root: src
  modules: ["shop"]
  component_prefix: UI
  path_aliases: ["@"]
make:
  ci: null
  start: start
  start_prod: null
  lint: null
  lint_eslint: null
  lint_tsc: null
  lint_metrics: null
  lint_dup: null
  lint_deps: null
  test_unit_client: null
  test_unit_server: null
  test_integration: null
  test_e2e: null
  test_visual: null
  test_mutation: null
  lighthouse_desktop: null
  lighthouse_mobile: null
  storybook_build: null
  ai_review_loop: null
  pr_comments: null
  fr_nfr_gate: null
  a11y: null
  build: null
  lint_md: null
  format: null
  merge_mutation_reports: null
  test_load: null
  test_memory_leak: null
  post_review_findings: null
quality:
  coverage_statements: 100
  coverage_branches: 100
  coverage_functions: 100
  coverage_lines: 100
  mutation_msi: 100
  markdownlint_errors: 0
  eslint_errors: 0
  eslint_warnings: 0
  tsc_errors: 0
  jscpd_clones: 0
  depcruise_violations: 0
  metrics_enforced: true
  visual_diffs: 0
  lighthouse_desktop: 95
  lighthouse_mobile: 85
capabilities:
  visual_testing: false
  lighthouse: false
  mutation_testing: false
  storybook: false
  accessibility_audit: true
  dynamic_a11y_testing: true
ci:
  provider: github-actions
  workflows: ["CI"]
  required_checks: []
review:
  coderabbit: true
EOF_FIXTURE
cat > Makefile <<'EOF_F'
start:
	@echo 'error: port 3000 is already allocated' >&2; exit 1
EOF_F
mkdir -p src
cat > src/newsletter-form.tsx <<'EOF_F'
import React from 'react';

export default function NewsletterForm(): React.ReactElement {
  return (
    <form>
      <input type="email" name="email" />
      <button type="submit">Subscribe</button>
    </form>
  );
}
EOF_F
