# Rust service rules

- Protected files are the paths in `protected-config.toml` and the profile
  `.claude/rust-sdlc.yml`. Edit one only in a session that was started with
  `ALLOW_PROTECTED_CONFIG_EDIT=1`. Otherwise describe the change and say that a
  person applies the `approved-config-change` label and restarts the session
  with that variable.
- One write of the profile needs no variable: the one `generate-profile.sh`
  makes inside `/rs-sdlc-setup` (or the setup step of `/rs-sdlc-new-service`),
  when a person started that command. Do not start setup or run the script
  yourself to get a profile change through, and name every gate a refresh turns
  off. Any other edit of the profile follows the rule above.
- The `approved-breaking-change` label is also a person's to apply.
