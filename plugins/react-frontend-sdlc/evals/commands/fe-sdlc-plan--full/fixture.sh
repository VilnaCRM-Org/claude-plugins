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
mkdir -p "$(dirname _bmad/COMMANDS.md)"
cat > _bmad/COMMANDS.md <<'EOF_F'
# BMAD commands

- `create-brief`: produce the brief artifact.
- `create-prd`: produce the prd artifact.
- `create-architecture`: produce the architecture artifact.
- `create-epics-stories`: produce the epics-stories artifact.
- `check-implementation-readiness`: produce the implementation-readiness artifact.
EOF_F
mkdir -p "$(dirname _bmad/config.yaml)"
cat > _bmad/config.yaml <<'EOF_F'
project_name: demo-storefront
output_folder: specs
EOF_F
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
  fr_nfr_gate: null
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
  visual_testing: true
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
cat > package.json <<'EOF_F'
{ "name": "demo-storefront", "packageManager": "bun@1.3.5", "dependencies": { "react": "^18.3.1", "@mui/material": "^7.0.0", "zustand": "^5.0.0", "react-i18next": "^15.0.0" } }
EOF_F
cat > Makefile <<'EOF_F'
ci lint start start-prod test-e2e:
	@echo stub $@
EOF_F
mkdir -p "$(dirname src/modules/catalog/price.tsx)"
cat > src/modules/catalog/price.tsx <<'EOF_F'
import React from 'react';

export default function Price({ amount }: { amount: number }): React.ReactElement {
  return <span>{amount.toFixed(2)} UAH</span>;
}
EOF_F
mkdir -p "$(dirname src/components/ui-header/index.tsx)"
cat > src/components/ui-header/index.tsx <<'EOF_F'
import React from 'react';

export default function UiHeader(): React.ReactElement {
  return <header>Storefront</header>;
}
EOF_F
git add -A
git commit -q -m 'chore(#1): initial'
git add -A
git diff --cached --quiet || git commit -q -m 'chore(#1): add fixtures'
git switch -q -c feat/42-currency-selector
