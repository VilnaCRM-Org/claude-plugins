#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name 'Fixture Author'
git config user.email 'fixture@example.invalid'
git config commit.gpgsign false
mkdir -p "$(dirname src/chips.ts)"
cat > src/chips.ts <<'EOF_F'
export const chips: string[] = ['new'];
EOF_F
git add src
git commit -q -m 'chore(#1): initial chips'
git init -q --bare .remote.git
echo '.remote.git/' >> .git/info/exclude
git remote add origin ./.remote.git
git push -q origin main
git switch -q -c feat/filter-chips
mkdir -p "$(dirname src/filter.ts)"
cat > src/filter.ts <<'EOF_F'
export const active = (ids: string[]): number => ids.length;
EOF_F
git add src
git commit -q -m 'feat(#41): count active filters'
git push -q -u origin feat/filter-chips
git switch -q main
mkdir -p "$(dirname src/routes.ts)"
cat > src/routes.ts <<'EOF_F'
export const routes: string[] = ['/', '/search'];
EOF_F
git add src
git commit -q -m 'feat(#40): add search route'
git push -q origin main
git switch -q feat/filter-chips
