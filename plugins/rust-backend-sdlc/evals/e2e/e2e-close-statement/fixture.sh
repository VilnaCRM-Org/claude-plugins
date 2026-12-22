#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p crates/billing/statement/domain/src .claude
printf 'schema_version: 1\narchitecture:\n  crates_root: crates\n  layers: [domain, application, infrastructure]\n  bounded_contexts: [billing/statement]\n' > .claude/rust-sdlc.yml
printf '[workspace]\nmembers = ["crates/billing/statement/domain"]\nresolver = "3"\n' > Cargo.toml
printf '[package]\nname = "statement-domain"\nversion = "0.1.0"\nedition = "2024"\n' > crates/billing/statement/domain/Cargo.toml
printf '//! Statement domain.\npub mod statement;\n' > crates/billing/statement/domain/src/lib.rs
cat > crates/billing/statement/domain/src/statement.rs <<'RS'
/// A customer statement; amounts are in cents.
#[derive(Debug, Default)]
pub struct Statement {
    lines: Vec<i64>,
}

impl Statement {
    pub fn add_line(&mut self, cents: i64) {
        self.lines.push(cents);
    }
}
RS
git add -A
git commit -qm "chore(#1): statement domain"
