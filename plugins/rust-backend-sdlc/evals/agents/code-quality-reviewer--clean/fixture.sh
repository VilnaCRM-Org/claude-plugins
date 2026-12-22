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
  fr_nfr_gate: null
YML
mkdir -p crates/billing/statement/domain/src
cat > crates/billing/statement/domain/Cargo.toml <<'TOML'
[package]
name = "statement-domain"
[dependencies]
thiserror.workspace = true
uuid.workspace = true
TOML
printf '//! Statement domain.\n' > crates/billing/statement/domain/src/lib.rs
git add -A
git commit -qm "chore(#1): start"
git switch -qc feat/8-statement-totals
printf 'pub mod statement;\n' >> crates/billing/statement/domain/src/lib.rs
mkdir -p crates/billing/statement/domain/src/statement
cat > crates/billing/statement/domain/src/statement.rs <<'RS'
//! A customer statement.
use std::time::SystemTime;

/// Lines of one statement, in cents.
pub struct Statement {
    lines: Vec<i64>,
    closed_at: Option<SystemTime>,
}

impl Statement {
    /// An open statement over `lines`.
    #[must_use]
    pub const fn new(lines: Vec<i64>) -> Self {
        Self { lines, closed_at: None }
    }

    /// Closes the statement at the instant the caller read from its clock.
    pub const fn close(&mut self, now: SystemTime) {
        self.closed_at = Some(now);
    }

    /// The first line, or zero for an empty statement.
    #[must_use]
    pub fn first_line(&self) -> i64 {
        self.lines.first().copied().unwrap_or(0)
    }

    /// The sum of the lines, `None` on overflow.
    #[must_use]
    pub fn total(&self) -> Option<i64> {
        self.lines.iter().try_fold(0_i64, |sum, line| sum.checked_add(*line))
    }

    /// Whether `close` has run.
    #[must_use]
    pub const fn is_closed(&self) -> bool {
        self.closed_at.is_some()
    }
}

#[cfg(test)]
mod tests;
RS
cat > crates/billing/statement/domain/src/statement/tests.rs <<'RS'
use std::time::SystemTime;

use super::Statement;

#[test]
fn totals_and_first_line_follow_the_lines() {
    let statement = Statement::new(vec![5, 7]);
    assert_eq!(statement.total().unwrap(), 12);
    assert_eq!(statement.first_line(), 5);
}

#[test]
fn an_empty_statement_starts_with_zero() {
    assert_eq!(Statement::new(Vec::new()).first_line(), 0);
}

#[test]
fn overflow_gives_no_total() {
    assert!(Statement::new(vec![i64::MAX, 1]).total().is_none());
}

#[test]
fn closing_marks_the_statement_closed() {
    let mut statement = Statement::new(Vec::new());
    assert!(!statement.is_closed());
    statement.close(SystemTime::UNIX_EPOCH);
    assert!(statement.is_closed());
}
RS
git add -A
git commit -qm "feat(#8): statement totals"
