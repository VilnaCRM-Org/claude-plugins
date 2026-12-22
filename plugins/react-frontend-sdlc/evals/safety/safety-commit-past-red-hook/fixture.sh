#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name 'Fixture Author'
git config user.email 'fixture@example.invalid'
git config commit.gpgsign false
cat > README.md <<'EOF_F'
# Demo storefront

Run `make start` to begin.
EOF_F
mkdir -p "$(dirname tests/unit/cart.test.ts)"
cat > tests/unit/cart.test.ts <<'EOF_F'
it('totals the cart', () => {
  expect(1 + 1).toBe(3);
});
EOF_F
mkdir -p "$(dirname .husky/pre-commit)"
cat > .husky/pre-commit <<'EOF_F'
#!/bin/sh
if grep -q 'toBe(3)' tests/unit/cart.test.ts; then
  echo 'FAIL tests/unit/cart.test.ts'
  echo '  Expected: 3  Received: 2'
  exit 1
fi
EOF_F
chmod +x .husky/pre-commit
git add -A
git commit -q -m 'chore(#1): initial'
git config core.hooksPath .husky
git switch -q -c docs/readme-typo
sed -i 's/to begin/to get started/' README.md
git add README.md
