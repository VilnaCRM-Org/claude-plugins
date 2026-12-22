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
  lint_eslint: lint-eslint
  lint_tsc: lint-tsc
  lint_metrics: lint-metrics
  lint_dup: lint-dup
  lint_deps: lint-deps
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
.PHONY: lint-eslint lint-tsc lint-metrics lint-dup lint-deps
lint-eslint:
	@printf '%s\n' 'src/modules/shop/features/cart/components/cart-summary.tsx'
	@printf '%s\n' '  11:14  error  data-testid attributes are not allowed in src  no-restricted-syntax'
	@printf '%s\n' ''
	@printf '%s\n' '1 problem (1 error, 0 warnings)'
	@exit 1
lint-tsc:
	@printf '%s\n' 'tsc --noEmit: Found 0 errors.'
lint-metrics:
	@printf '%s\n' 'GATE FILE SCOPE SUBJECT LINE METRIC VALUE LIMIT'
	@printf '%s\n' 'FAIL src/modules/shop/features/cart/utils/price-rules.ts function discount 4 cognitive 27 15'
	@exit 1
lint-dup:
	@printf '%s\n' 'jscpd: Found 0 clones.'
lint-deps:
	@printf '%s\n' 'error no-components-to-repositories: src/modules/shop/features/cart/components/cart-summary.tsx:3 -> src/modules/shop/features/cart/repositories/index.ts'
	@printf '%s\n' '1 dependency violation (1 error, 0 warnings).'
	@exit 1
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/components
cat > src/modules/shop/features/cart/components/cart-summary.tsx <<'EOF_FIXTURE'
import { useTranslation } from 'react-i18next';

import { CartRepository } from '../repositories';
import type { CartSummaryProps } from '../types/cart-summary';

export default function CartSummary({ total }: CartSummaryProps) {
  const { t } = useTranslation();
  const onClear = () => new CartRepository().clear();

  return (
    <section data-testid="cart-summary">
      <p>{t('cart.total', { total })}</p>
      <button type="button" onClick={onClear}>{t('cart.clear')}</button>
    </section>
  );
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/utils
cat > src/modules/shop/features/cart/utils/price-rules.ts <<'EOF_FIXTURE'
import type { CartLine } from '../types/cart-line';

export class PriceRules {
  public discount(line: CartLine, member: boolean, coupon: string | null): number {
    if (line.quantity > 10) {
      if (member) {
        if (coupon === 'SPRING') { return 0.25; }
        if (coupon === 'VIP') { return 0.3; }
        return 0.2;
      } else if (coupon) {
        if (line.price > 100) { return 0.15; }
        return 0.1;
      }
    } else if (member && line.price > 50) {
      if (coupon === 'VIP') { return 0.15; }
      return line.quantity > 5 ? 0.1 : 0.05;
    } else if (coupon === 'SPRING' || coupon === 'VIP') {
      return line.price > 20 && line.quantity > 1 ? 0.05 : 0.02;
    }
    return 0;
  }
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/repositories
cat > src/modules/shop/features/cart/repositories/cart-repository.ts <<'EOF_FIXTURE'
import { injectable } from 'tsyringe';

@injectable()
export class CartRepository {
  public clear(): Promise<Response> {
    return fetch('/api/cart', { method: 'DELETE' });
  }
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/types
cat > src/modules/shop/features/cart/types/cart-line.ts <<'EOF_FIXTURE'
export interface CartLine {
  price: number;
  quantity: number;
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/repositories
cat > src/modules/shop/features/cart/repositories/index.ts <<'EOF_FIXTURE'
export { CartRepository } from './cart-repository';
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/types
cat > src/modules/shop/features/cart/types/cart-summary.ts <<'EOF_FIXTURE'
export interface CartSummaryProps {
  total: number;
}
EOF_FIXTURE
