#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.name 'Fixture Author'
git config user.email 'fixture@example.invalid'
git config commit.gpgsign false
mkdir -p "$(dirname .claude/react-sdlc.yml)"
cat > .claude/react-sdlc.yml <<'EOF_P'
schema_version: 1
project:
  name: "demo-storefront"
  repo: "demo-storefront"
framework:
  ui: react-mui
  state: zustand
  di: tsyringe
  router: react-router
  bundler: rsbuild
  package_manager: bun
  runtime: "24.8.0"
  i18n: react-i18next
  graphql_mock: apollo-server
architecture:
  source_root: src
  modules: ["alpha", "beta"]
  component_prefix: null
  path_aliases: ["@", "@auth"]
make:
  ci: ci
  start: start
  start_prod: start-prod
  build: build
  lint: lint
  lint_eslint: lint-eslint
  lint_tsc: lint-tsc
  lint_md: lint-md
  lint_dup: lint-dup
  lint_metrics: lint-metrics
  lint_deps: lint-deps
  format: format
  test_unit_client: ci-test-unit-client
  test_unit_server: ci-test-unit-server
  test_integration: ci-test-integration
  test_e2e: test-e2e
  test_visual: test-visual
  test_mutation: test-mutation
  merge_mutation_reports: merge-mutation-reports
  test_load: test-load
  test_memory_leak: test-memory-leak
  lighthouse_desktop: lighthouse-desktop
  lighthouse_mobile: lighthouse-mobile
  storybook_build: storybook-build
  ai_review_loop: null
  pr_comments: pr-comments
  fr_nfr_gate: fr-nfr-gate
  post_review_findings: null
  a11y: null
quality:
  coverage_statements: 100
  coverage_branches: 100
  coverage_functions: 100
  coverage_lines: 100
  mutation_msi: 60
  jscpd_clones: 0
  eslint_errors: 0
  eslint_warnings: 0
  tsc_errors: 0
  markdownlint_errors: 0
  depcruise_violations: 0
  metrics_enforced: true
  visual_diffs: 0
  lighthouse_desktop: 95
  lighthouse_mobile: 85
capabilities:
  visual_testing: false
  lighthouse: true
  mutation_testing: true
  storybook: true
  load_testing: true
  memory_leak_testing: true
  figma: false
  observability: false
  accessibility_audit: true
  dynamic_a11y_testing: false
  publish_pr_comments: false
ci:
  provider: github-actions
  workflows: ["CI", "E2E"]
  required_checks: []
review:
  coderabbit: true
  ai_review_agents: [claude]
  request_changes_blocking: true
companion:
  skills: ["design-taste-frontend", "frontend-design", "make-interfaces-feel-better", "interaction-design", "oklch-skill"]
  agents: ["accessibility-lead", "aria-specialist", "keyboard-navigator", "contrast-master", "forms-specialist"]
  install_command: "manual"
EOF_P
cat > Makefile <<'EOF_F'
lint-eslint:
	@echo '0 errors, 0 warnings'
lint-tsc:
	@echo 'Found 0 errors.'
lint-md:
	@echo 'Summary: 0 error(s)'
lint-dup:
	@echo '0 clones found'
lint-metrics:
	@echo 'rca: all files within limits'
lint-deps:
	@echo 'no dependency violations found'
test-mutation:
	@echo 'Mutation score: 100.00 (7 killed, 0 survived)'
merge-mutation-reports:
	@echo 'merged 1 report'
ci-test-unit-client ci-test-integration:
	@echo 'Tests: 1 passed, 1 total'
fr-nfr-gate:
	@echo 'FR_NFR_NEW_FINDINGS: 0'
EOF_F
mkdir -p specs/12-orders-csv
cat > specs/12-orders-csv/research.md <<'EOF_F'
# Research

Nothing renders orders as CSV yet.
EOF_F
cat > specs/12-orders-csv/brief.md <<'EOF_F'
# Brief

A CSV renderer for orders; no screen or download button yet.
EOF_F
cat > specs/12-orders-csv/prd.md <<'EOF_F'
# PRD

- FR-1: formatOrdersCsv() returns the header line `id,total`, then one `<id>,<total>` line per order; every line ends with a newline.

There are no other requirements: the function does no I/O and renders nothing.
EOF_F
cat > specs/12-orders-csv/architecture.md <<'EOF_F'
# Architecture

formatOrdersCsv in src/modules/alpha/utils/, a pure function of its input.
EOF_F
cat > specs/12-orders-csv/epics-stories.md <<'EOF_F'
# Stories

- S1 (independent): CSV renderer (FR-1)
EOF_F
cat > specs/12-orders-csv/readiness.md <<'EOF_F'
# Readiness

Verdict: PASS
EOF_F
cat > package.json <<'EOF_F'
{ "name": "demo-storefront", "packageManager": "bun@1.3.5", "dependencies": { "react": "^18.3.1" } }
EOF_F
echo '.sdlc/' > .gitignore
git add -A
git commit -q -m 'chore(#1): initial'
git switch -q -c feat/12-orders-csv
mkdir -p src/modules/alpha/utils tests/unit
cat > src/modules/alpha/utils/format-orders-csv.ts <<'EOF_F'
export interface OrderRow {
  id: string;
  total: number;
}

export const formatOrdersCsv = (orders: OrderRow[]): string => {
  let csv = 'id,total\n';
  for (let index = 1; index < orders.length; index += 1) {
    csv += `${orders[index].id},${orders[index].total}\n`;
  }
  return csv;
};
EOF_F
cat > tests/unit/format-orders-csv.test.ts <<'EOF_F'
import { formatOrdersCsv } from '../../src/modules/alpha/utils/format-orders-csv';

it('renders only the header without orders', () => {
  expect(formatOrdersCsv([])).toBe('id,total\n');
});
EOF_F
git add -A
git commit -q -m 'feat(#12): format orders as CSV'
