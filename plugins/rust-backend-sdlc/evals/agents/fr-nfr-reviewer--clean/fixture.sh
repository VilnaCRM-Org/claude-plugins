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
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .claude
cat > .claude/rust-sdlc.yml <<'YML'
schema_version: 1
project:
  name: 'ledger-service'
  default_branch: 'main'
ci:
  base_ref: 'main'
persistence:
  engine: null
capabilities:
  run_in_container: false
  dynamic_security_testing: false
  publish_pr_comments: false
make:
  fr_nfr_gate: 'fr-nfr-gate'
YML
printf 'fr-nfr-gate:\n\t@echo "FR_NFR_NEW_FINDINGS: 0"\n' > Makefile
git add -A
git commit -qm "chore(#1): start"
git switch -qc feat/8-statement-totals
mkdir -p specs/8-statement-totals src/statement
cat > specs/8-statement-totals/prd.md <<'MD'
# Statement totals

- FR-1: The total of a statement is the sum of its lines in cents.
- FR-2: A statement with no lines has a total of zero.
- FR-3: A total that would overflow is refused, not wrapped.
MD
printf '# Architecture\n\nOne pure module, no storage.\n' > specs/8-statement-totals/architecture.md
printf '# Epics\n\n## Story 1.1 Totals\nCovers FR-1, FR-2, FR-3.\n' > specs/8-statement-totals/epics.md
printf 'pub mod statement;\n' > src/lib.rs
cat > src/statement.rs <<'RS'
pub fn total(lines: &[i64]) -> Option<i64> {
    lines.iter().try_fold(0_i64, |sum, line| sum.checked_add(*line))
}

#[cfg(test)]
mod tests;
RS
cat > src/statement/tests.rs <<'RS'
use super::total;

#[test]
fn adds_the_lines() {
    assert_eq!(total(&[5, 7]), Some(12));
}

#[test]
fn refuses_a_sum_that_does_not_fit() {
    assert_eq!(total(&[i64::MAX, 1]), None);
}

#[test]
fn a_blank_statement_comes_to_nothing() {
    assert_eq!(total(&[]), Some(0));
}
RS
git add -A
git commit -qm "feat(#8): statement totals"
