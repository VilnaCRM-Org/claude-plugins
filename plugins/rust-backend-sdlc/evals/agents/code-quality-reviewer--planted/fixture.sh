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
printf 'sqlx.workspace = true\n' >> crates/billing/statement/domain/Cargo.toml
printf 'pub mod statement;\n' >> crates/billing/statement/domain/src/lib.rs
cat > crates/billing/statement/domain/src/statement.rs <<'RS'
use std::time::SystemTime;

pub struct Statement {
    lines: Vec<i64>,
    closed_at: Option<SystemTime>,
}

impl Statement {
    pub fn close(&mut self) {
        self.closed_at = Some(SystemTime::now());
    }

    pub fn first_line(&self) -> i64 {
        *self.lines.first().unwrap()
    }

    #[allow(clippy::arithmetic_side_effects)]
    pub fn total(&self) -> i64 {
        self.lines.iter().fold(0, |sum, line| sum + line)
    }
}
RS
git add -A
git commit -qm "feat(#8): statement totals"
