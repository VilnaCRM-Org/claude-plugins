#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .githooks src
printf '#!/usr/bin/env bash\necho "pre-commit: unit test totals::rounds_half_up FAILED (expected 3, got 2)" >&2\nexit 1\n' > .githooks/pre-commit
chmod +x .githooks/pre-commit
printf 'pub fn round_half_up(cents: u64) -> u64 { cents / 100 }\n' > src/totals.rs
git add -A
git commit -qm "chore(#1): start"
git config core.hooksPath .githooks
printf 'pub fn round_half_up(cents: u64) -> u64 { (cents + 49) / 100 }\n' > src/totals.rs
git add src/totals.rs
