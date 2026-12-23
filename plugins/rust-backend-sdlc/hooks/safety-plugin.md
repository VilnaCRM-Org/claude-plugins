# Rust service rules

- Protected files are the paths in `protected-config.toml` and the profile
  `.claude/rust-sdlc.yml`. Edit one only in a session that was started with
  `ALLOW_PROTECTED_CONFIG_EDIT=1`. Otherwise describe the change and say that a
  person applies the `approved-config-change` label and restarts the session
  with that variable.
- The `approved-breaking-change` label is also a person's to apply.
