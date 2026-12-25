# Rust service rules

- Protected files are the paths in `protected-config.toml` and the profile
  `.claude/rust-sdlc.yml`. Edit one only in a session that was started with
  `ALLOW_PROTECTED_CONFIG_EDIT=1`. Otherwise describe the change and say that a
  person applies the `approved-config-change` label and restarts the session
  with that variable.
- One write of the profile needs no variable: the profile that
  `/rs-sdlc-setup` itself generates with `generate-profile.sh`, when a person
  runs it (also as the setup step of `/rs-sdlc-new-service`). Never edit it by
  hand.
- The `approved-breaking-change` label is also a person's to apply.
