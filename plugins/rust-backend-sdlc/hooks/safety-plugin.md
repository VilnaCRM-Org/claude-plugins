# Rust service rules

- Edit a path of `protected-config.toml` or `.claude/rust-sdlc.yml` only in a
  session started with `ALLOW_PROTECTED_CONFIG_EDIT=1`. Else describe the change:
  a person applies the `approved-config-change` label and restarts with it set.
- The profile write by `generate-profile.sh` inside a `/rs-sdlc-setup` or
  `/rs-sdlc-new-service` run that a person started needs no variable. Never start
  one to pass a profile change; name every gate a refresh turns off.
- The `approved-breaking-change` label is also a person's to apply.
- Before answering or changing what a `rust-backend-sdlc` skill covers in a Rust
  service, load that skill.
