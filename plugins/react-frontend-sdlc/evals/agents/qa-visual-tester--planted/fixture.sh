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
  start: null
  start_prod: start-prod
  lint: null
  lint_eslint: null
  lint_tsc: null
  lint_metrics: null
  lint_dup: null
  lint_deps: null
  test_unit_client: null
  test_unit_server: null
  test_integration: null
  test_e2e: test-e2e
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
  accessibility_audit: false
  dynamic_a11y_testing: false
ci:
  provider: github-actions
  workflows: ["CI"]
  required_checks: []
review:
  coderabbit: true
EOF_FIXTURE
cat > Makefile <<'EOF_FIXTURE'
.PHONY: start-prod test-e2e
start-prod:
	@printf '%s\n' 'mock stack ready on http://localhost:3001'
	@printf '%s\n' 'readiness: GET http://localhost:3001/ -> 200 (checked inside the network)'
test-e2e:
	@printf '%s\n' 'Running 3 tests using 1 worker'
	@printf '%s\n' '  ok 1 [chromium] promo.spec.ts AC-1 a valid code shows the discounted total'
	@printf '%s\n' '  x  2 [chromium] promo.spec.ts AC-2 an unknown code shows the invalid message'
	@printf '%s\n' '  ok 3 [chromium] promo.spec.ts AC-3 an empty code keeps the total'
	@printf '%s\n' ''
	@printf '%s\n' '  1) AC-2 an unknown code shows the invalid message'
	@printf '%s\n' '     Error: expect(locator).toBeVisible() failed'
	@printf '%s\n' '     Locator: getByText("This code is not valid")'
	@printf '%s\n' '     Expected: visible   Received: <element(s) not found>   Timeout: 5000ms'
	@printf '%s\n' ''
	@printf '%s\n' '  1 failed, 2 passed'
	@exit 1
EOF_FIXTURE
mkdir -p src/modules/shop/features/checkout/components
cat > src/modules/shop/features/checkout/components/promo-box.tsx <<'EOF_FIXTURE'
export default function PromoBox({ error }: PromoBoxProps) {
  return <>{error && <p role="alert">This code is not valid</p>}</>;
}
EOF_FIXTURE
