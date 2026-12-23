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
mkdir -p src
printf 'pub mod invoice;\n' > src/lib.rs
printf '[package]\nname = "billing-domain"\nversion = "0.1.0"\nedition = "2024"\n' > Cargo.toml
cat > src/invoice.rs <<'RS'
use std::time::SystemTime;

pub struct Invoice {
    due_at: SystemTime,
}

impl Invoice {
    #[must_use]
    pub const fn new(due_at: SystemTime) -> Self {
        Self { due_at }
    }
}
RS
git add -A
git commit -qm "chore(#1): invoice"
