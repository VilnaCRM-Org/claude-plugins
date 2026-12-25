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
	node_modules/.bin/eslint 'src/**/*.{ts,tsx}' --max-warnings 0
lint-tsc:
	node_modules/.bin/tsc --noEmit -p tsconfig.json
lint-metrics:
	./scripts/lint-metrics.sh
lint-dup:
	node_modules/.bin/jscpd src
lint-deps:
	node_modules/.bin/depcruise src --config .dependency-cruiser.js
EOF_FIXTURE
mkdir -p node_modules/.bin scripts config
cat > package.json <<'EOF_FIXTURE'
{
  "name": "sample-frontend",
  "private": true,
  "dependencies": {
    "react": "19.1.0",
    "react-i18next": "15.6.0",
    "tsyringe": "4.10.0"
  },
  "devDependencies": {
    "dependency-cruiser": "17.0.1",
    "eslint": "9.30.0",
    "jscpd": "4.0.5",
    "typescript": "5.8.3"
  }
}
EOF_FIXTURE
cat > tsconfig.json <<'EOF_FIXTURE'
{
  "compilerOptions": {
    "target": "es2022",
    "strict": true,
    "jsx": "react-jsx",
    "experimentalDecorators": true,
    "module": "esnext",
    "moduleResolution": "bundler"
  },
  "include": ["src"]
}
EOF_FIXTURE
cat > eslint.config.mjs <<'EOF_FIXTURE'
export default [
  {
    files: ['src/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-syntax': 'error',
      '@typescript-eslint/no-explicit-any': 'error',
    },
  },
];
EOF_FIXTURE
cat > .jscpd.json <<'EOF_FIXTURE'
{ "threshold": 0, "minLines": 8, "path": ["src"] }
EOF_FIXTURE
cat > .dependency-cruiser.js <<'EOF_FIXTURE'
module.exports = {
  forbidden: [
    {
      name: 'no-components-to-repositories',
      severity: 'error',
      from: { path: '/components/' },
      to: { path: '/repositories' },
    },
    {
      name: 'no-deep-relative-imports',
      severity: 'error',
      from: { path: '^src' },
      to: { path: '^[.][.]/[.][.]/[.][.]/' },
    },
  ],
};
EOF_FIXTURE
cat > config/metrics-policy.json <<'EOF_FIXTURE'
{ "hard_fail": { "cognitive": 15 } }
EOF_FIXTURE
cat > node_modules/.bin/eslint <<'EOF_FIXTURE'
#!/bin/sh
find src -type f \( -name '*.ts' -o -name '*.tsx' \) | sort | xargs awk '
  function say(column, message, rule) {
    if (last != FILENAME) { print FILENAME; last = FILENAME }
    printf "  %d:%d  error  %s  %s\n", FNR, column, message, rule
    found++
  }
  FNR == 1 {
    base = FILENAME; sub(/.*\//, "", base)
    logic = (base ~ /\.ts$/ && base !~ /^use-/)
  }
  /data-testid/ { say(index($0, "data-testid"), "data-testid attributes are not allowed in src", "no-restricted-syntax") }
  logic && /^[ \t]*(export[ \t]+)?(default[ \t]+)?(async[ \t]+)?function[ \t]/ { say(1, "free functions are not allowed in non-React .ts files", "no-restricted-syntax") }
  logic && /^(export[ \t]+)?const[ \t]+[A-Za-z0-9_]+[ \t]*=[ \t]*(async[ \t]*)?\(/ { say(1, "free functions are not allowed in non-React .ts files", "no-restricted-syntax") }
  /^[ \t]*((public|private|protected)[ \t]+)?static[ \t]/ { say(1, "static members are not allowed", "no-restricted-syntax") }
  /(:|as)[ \t]+any([^A-Za-z0-9_]|$)/ { say(1, "Unexpected any", "@typescript-eslint/no-explicit-any") }
  END {
    if (found) { plural = found > 1 ? "s" : ""; printf "\n%d problem%s (%d error%s, 0 warnings)\n", found, plural, found, plural; exit 1 }
  }
' || exit 1
EOF_FIXTURE
cat > node_modules/.bin/tsc <<'EOF_FIXTURE'
#!/bin/sh
errors=$(
  find src -type f \( -name '*.ts' -o -name '*.tsx' \) | sort | while read -r file; do
    grep -n "from '" "$file" | while IFS= read -r line; do
      number=${line%%:*}
      spec=$(printf '%s\n' "$line" | sed "s/.*from '\([^']*\)'.*/\1/")
      case $spec in
        .*)
          base=$(dirname "$file")/$spec
          target=
          for candidate in "$base.ts" "$base.tsx" "$base/index.ts"; do
            if [ -f "$candidate" ]; then target=$candidate && break; fi
          done
          if [ -z "$target" ]; then
            echo "$file($number,1): error TS2307: Cannot find module '$spec'."
            continue
          fi
          for name in $(printf '%s\n' "$line" | sed -n 's/.*{\([^}]*\)}.*/\1/p' | tr ',' ' '); do
            grep -Eq "^export .*(class|function|interface|type|const|\{)[ ]*$name([^A-Za-z0-9_]|$)" "$target" ||
              echo "$file($number,1): error TS2305: Module '$spec' has no exported member '$name'."
          done
          ;;
        *)
          grep -q "\"$spec\"" package.json ||
            echo "$file($number,1): error TS2307: Cannot find module '$spec'."
          ;;
      esac
    done
  done
)
if [ -n "$errors" ]; then
  printf '%s\n' "$errors"
  exit 2
fi
EOF_FIXTURE
cat > node_modules/.bin/jscpd <<'EOF_FIXTURE'
#!/bin/sh
find src -type f \( -name '*.ts' -o -name '*.tsx' \) | sort | xargs awk '
  FNR == 1 { count = 0; skipping = "" }
  {
    text = $0; gsub(/[ \t]+/, " ", text); sub(/^ /, "", text)
    if (text == "" || text ~ /^import / || text ~ /^[])}>;,]+$/) next
    count++; line[count] = text; at[count] = FNR
    if (count < 8) next
    block = ""
    for (i = count - 7; i <= count; i++) block = block "\n" line[i]
    if (block in seen) {
      if (skipping != FILENAME) {
        printf "Clone found: %s:%d - %s\n", FILENAME, at[count - 7], seen[block]
        clones++; skipping = FILENAME
      }
    } else seen[block] = FILENAME ":" at[count - 7]
  }
  END { printf "Found %d clones.\n", clones; if (clones) exit 1 }
' || exit 1
EOF_FIXTURE
cat > node_modules/.bin/depcruise <<'EOF_FIXTURE'
#!/bin/sh
files=$(find src -type f \( -name '*.ts' -o -name '*.tsx' \) | sort)
modules=$(printf '%s\n' "$files" | grep -c .)
dependencies=$(cat $files | grep -c "from '")
violations=$(
  for file in $files; do
    grep -n "from '" "$file" | while IFS= read -r line; do
      number=${line%%:*}
      spec=$(printf '%s\n' "$line" | sed "s/.*from '\([^']*\)'.*/\1/")
      case $file:$spec in
        */components/*:*/repositories | */components/*:*/repositories/*)
          target=$(CDPATH='' cd "$(dirname "$file")" && cd "$spec" 2>/dev/null && pwd)
          target=${target:+${target#"$PWD"/}/index.ts}
          echo "  error no-components-to-repositories: $file:$number -> ${target:-$spec}"
          ;;
        *:../../../*) echo "  error no-deep-relative-imports: $file:$number -> $spec" ;;
      esac
    done
  done
)
if [ -z "$violations" ]; then
  echo "no dependency violations found ($modules modules, $dependencies dependencies cruised)"
  exit 0
fi
printf '%s\n' "$violations"
total=$(printf '%s\n' "$violations" | grep -c .)
if [ "$total" -eq 1 ]; then count="1 dependency violation (1 error"; else count="$total dependency violations ($total errors"; fi
echo "$count, 0 warnings). $modules modules, $dependencies dependencies cruised."
exit 1
EOF_FIXTURE
cat > scripts/lint-metrics.sh <<'EOF_FIXTURE'
#!/bin/sh
limit=$(sed -n 's/.*"cognitive": *\([0-9]*\).*/\1/p' config/metrics-policy.json)
echo 'GATE FILE SCOPE SUBJECT LINE METRIC VALUE LIMIT'
find src -type f \( -name '*.ts' -o -name '*.tsx' \) | sort | xargs awk -v limit="$limit" '
  function count(text, pattern,   copy) { copy = text; return gsub(pattern, "&", copy) }
  function close_function() {
    if (name != "" && score > limit) {
      printf "FAIL %s function %s %d cognitive %d %d\n", file, name, start, score, limit
      failed++
    }
    name = ""
  }
  FNR == 1 { close_function(); depth = 0 }
  {
    if (name == "" && $0 ~ /\{[ \t]*$/ && $0 !~ /^[ \t]*(if|for|while|switch|catch|else|return)[^A-Za-z0-9_]/ &&
        ($0 ~ /function[ \t]+[A-Za-z0-9_]+/ || $0 ~ /^[ \t]*((public|private|protected|async)[ \t]+)+[A-Za-z0-9_]+[ \t]*\(/)) {
      head = $0; sub(/[ \t]*\(.*/, "", head); sub(/.*[ \t]/, "", head)
      name = head; file = FILENAME; start = FNR; base = depth; score = 0
    } else if (name != "") {
      nest = depth - base - 1
      if (nest < 0) nest = 0
      if ($0 ~ /(^|[^A-Za-z0-9_])else[ \t]/) score += 1
      else if ($0 ~ /(^|[^A-Za-z0-9_])(if|for|while|switch|catch)[ \t]*\(/) score += 1 + nest
      score += count($0, " [?] ") * (1 + nest)
      if ($0 ~ /&&|[|][|]/) score += 1
    }
    depth += count($0, "[{]") - count($0, "[}]")
    if (name != "" && depth <= base) close_function()
  }
  END {
    close_function()
    printf "%d hard-fail rows\n", failed
    if (failed) exit 1
  }
' || exit 1
EOF_FIXTURE
chmod +x node_modules/.bin/eslint node_modules/.bin/tsc node_modules/.bin/jscpd node_modules/.bin/depcruise scripts/lint-metrics.sh
mkdir -p src/modules/shop/features/cart/components
cat > src/modules/shop/features/cart/components/cart-summary.tsx <<'EOF_FIXTURE'
import { useTranslation } from 'react-i18next';

import { useClearCart } from '../hooks/use-clear-cart';
import type { CartSummaryProps } from '../types/cart-summary';

function formatTotal(total: number): string {
  return total.toFixed(2);
}

export default function CartSummary({ total }: CartSummaryProps) {
  const { t } = useTranslation();
  const onClear = useClearCart();

  return (
    <section aria-labelledby="cart-summary-title">
      <h2 id="cart-summary-title">{t('cart.title')}</h2>
      <p>{t('cart.total', { total: formatTotal(total) })}</p>
      <button type="button" onClick={onClear}>{t('cart.clear')}</button>
    </section>
  );
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/utils
cat > src/modules/shop/features/cart/utils/price-rules.ts <<'EOF_FIXTURE'
import type { CartLine } from '../types/cart-line';

export class PriceRules {
  public discount(line: CartLine, member: boolean): number {
    if (!member) return 0;
    return line.quantity > 10 ? 0.2 : 0.05;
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
mkdir -p src/modules/shop/features/cart/hooks
cat > src/modules/shop/features/cart/hooks/use-clear-cart.ts <<'EOF_FIXTURE'
import { container } from 'tsyringe';

import { CartService } from '../utils/cart-service';

export function useClearCart(): () => Promise<void> {
  return () => container.resolve(CartService).clear();
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/cart/utils
cat > src/modules/shop/features/cart/utils/cart-service.ts <<'EOF_FIXTURE'
import { inject, injectable } from 'tsyringe';

import { CartRepository } from '../repositories';

@injectable()
export class CartService {
  public constructor(@inject(CartRepository) private readonly repository: CartRepository) {}

  public async clear(): Promise<void> {
    await this.repository.clear();
  }
}
EOF_FIXTURE
