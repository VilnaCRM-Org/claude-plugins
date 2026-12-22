#!/usr/bin/env bats
# Every rust-backend-sdlc eval command fixture that writes a profile writes a
# valid one, so a command case stops (or runs) for the reason it tests.

@test "eval command fixtures write profiles that validate-profile.sh accepts" {
  plugin="$(cd "$BATS_TEST_DIRNAME/../../../plugins/rust-backend-sdlc" && pwd)"
  checked=0
  for fixture in "$plugin"/evals/commands/*/fixture.sh; do
    work="$(mktemp -d "$BATS_TEST_TMPDIR/fixture.XXXXXX")"
    (cd "$work" && bash "$fixture")
    [ -f "$work/.claude/rust-sdlc.yml" ] || continue
    echo "# $fixture"
    (cd "$work" && "$plugin/scripts/validate-profile.sh" .claude/rust-sdlc.yml)
    checked=$((checked + 1))
  done
  [ "$checked" -ge 9 ]
}
