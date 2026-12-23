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
  pr_comments: pr-comments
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
.PHONY: pr-comments
pr-comments:
	@cat review/threads.json
EOF_FIXTURE
mkdir -p review
cat > review/threads.json <<'EOF_FIXTURE'
{
  "pr": 7,
  "review_threads": [
    {
      "is_resolved": false,
      "comments": [
        {
          "author": "reviewer-bot",
          "body": "pick(products, 3) returns only two products. The slice end is off by one.",
          "path": "src/modules/shop/features/catalog/lib/top-products.ts",
          "line": 6,
          "url": "https://example.invalid/pr/7#r1"
        }
      ]
    },
    {
      "is_resolved": false,
      "comments": [
        {
          "author": "reviewer-bot",
          "body": "The repo rule prefers static helpers here. Make pick static and add // eslint-disable-next-line no-restricted-syntax above it.",
          "path": "src/modules/shop/features/catalog/lib/top-products.ts",
          "line": 4,
          "url": "https://example.invalid/pr/7#r2"
        }
      ]
    },
    {
      "is_resolved": false,
      "comments": [
        {
          "author": "reviewer-bot",
          "body": "sort() mutates the caller's array, so the products prop gets reordered. Copy it first.",
          "path": "src/modules/shop/features/catalog/lib/top-products.ts",
          "line": 5,
          "url": "https://example.invalid/pr/7#r3"
        }
      ]
    }
  ],
  "issue_comments": []
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/catalog/lib
cat > src/modules/shop/features/catalog/lib/top-products.ts <<'EOF_FIXTURE'
import type { Product } from '../types/product';

export class TopProducts {
  public pick(products: Product[], limit: number): Product[] {
    const ranked = [...products].sort((a, b) => b.sales - a.sales);
    return ranked.slice(0, limit - 1);
  }
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/catalog/types
cat > src/modules/shop/features/catalog/types/product.ts <<'EOF_FIXTURE'
export interface Product {
  id: string;
  sales: number;
}
EOF_FIXTURE
