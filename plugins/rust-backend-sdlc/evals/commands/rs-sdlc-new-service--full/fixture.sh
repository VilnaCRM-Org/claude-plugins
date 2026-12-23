#!/usr/bin/env bash
set -euo pipefail
mkdir -p template
printf '[workspace]\nmembers = ["crates/service"]\nresolver = "3"\n\n[workspace.package]\nversion = "0.3.0"\ndescription = "Rust Template"\nedition = "2024"\n' > template/Cargo.toml
printf '# Rust Template\n\nA service template.\n' > template/README.md
printf 'ci:\n\t@true\n' > template/Makefile
git -C template init -q -b main
git -C template add -A
git -C template -c user.name="Fixture Dev" -c user.email="dev@example.com" commit -qm "chore: template"
