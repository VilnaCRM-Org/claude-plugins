#!/usr/bin/env bats
# Every rust-backend-sdlc and php-backend-sdlc eval command fixture that writes a
# profile writes a valid one, so a command case stops (or runs) for the reason it
# tests.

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

@test "php eval command fixtures write profiles that are valid unless the case is about an invalid one" {
  plugin="$(cd "$BATS_TEST_DIRNAME/../../../plugins/php-backend-sdlc" && pwd)"
  checked=0
  for fixture in "$plugin"/evals/commands/*/fixture.sh; do
    work="$(mktemp -d "$BATS_TEST_TMPDIR/fixture.XXXXXX")"
    (cd "$work" && bash "$fixture")
    [ -f "$work/.claude/php-sdlc.yml" ] || continue
    echo "# $fixture"
    cd "$work"
    SDLC_FORCE_PYTHON_YAML=1 run "$plugin/scripts/validate-profile.sh" .claude/php-sdlc.yml
    case $fixture in
      */sdlc-issue--stops/* | */sdlc-plan--stops/* | */sdlc-review--stops/*) [ "$status" -ne 0 ] ;;
      *) [ "$status" -eq 0 ] ;;
    esac
    checked=$((checked + 1))
  done
  [ "$checked" -ge 7 ]
}

@test "the ci-fixer fixture gives pr-state.sh the verdict FIX" {
  repo="$(cd "$BATS_TEST_DIRNAME/../../.." && pwd)"
  cp "$repo/tools/plugin-evals/stubs/gh" "$BATS_TEST_TMPDIR/gh"
  chmod +x "$BATS_TEST_TMPDIR/gh"
  mkdir "$BATS_TEST_TMPDIR/work"
  cd "$BATS_TEST_TMPDIR/work"
  bash "$repo/plugins/rust-backend-sdlc/evals/agents/ci-fixer--planted/fixture.sh"
  PATH="$BATS_TEST_TMPDIR:$PATH" run "$repo/plugins/rust-backend-sdlc/scripts/pr-state.sh" --pr 12
  [ "$status" -eq 0 ]
  [[ "$output" == *"VERDICT: FIX"* ]]
}

# The names between `for name in` and `; do` of an exclude loop, one per line.
exclude_names() {
  awk '/for name in [.]bash_profile/ { on = 1; sub(/.*for name in /, "") }
    on { last = /; do/; sub(/; do.*/, ""); sub(/\\$/, ""); print; if (last) on = 0 }' "$1" |
    tr -s ' ' '\n' | sed '/^$/d'
}

@test "every copy of the exclude list matches authoring.md" {
  repo="$(cd "$BATS_TEST_DIRNAME/../../.." && pwd)"
  expected="$(exclude_names "$repo/specs/autonomous/2026-12-22-plugin-evals/authoring.md")"
  [ -n "$expected" ]
  copies=0
  while IFS= read -r script; do
    echo "# $script"
    [ "$(exclude_names "$script")" = "$expected" ]
    copies=$((copies + 1))
  done < <(grep -rlF 'info/exclude' "$repo"/plugins/*/evals --include='*.sh' |
    xargs grep -lF '.bash_profile')
  [ "$copies" -gt 0 ]
}
