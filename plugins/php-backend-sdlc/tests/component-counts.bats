#!/usr/bin/env bats
# Component-count + load-integrity tests (Story E7-S2, NFR-1).
#
# Asserts the exact install-cache layout — 9 commands / 13 agents /
# 23 skills + 2 loose meta-guides — so the suite fails when any
# component file is removed or added. Also checks the load-integrity
# invariants the CI frontmatter-check and manifest-validate jobs
# enforce, so a broken component is caught locally before push.
#
# `claude plugin` listing smoke (NFR-1): after
# `claude plugin install php-backend-sdlc@vilnacrm-plugins`, the
# `/plugin` manager must list all 9 commands, 13 agents, and 23 skills;
# these counts are the canonical reference for that manual check.

setup() {
  PLUGIN_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  REPO_ROOT="$(cd "$PLUGIN_ROOT/../.." && pwd)"
}

# Print the frontmatter block of $1 (between the leading '---' fences);
# empty output when the file has no frontmatter.
extract_frontmatter() {
  awk 'NR==1 { if ($0 != "---") exit; next } /^---$/ { exit } { print }' "$1"
}

# Fail unless the frontmatter of $1 declares every key in $2.. with a
# non-empty value (scalar on the key line, or a block/list value
# continued on indented lines below it).
assert_frontmatter_keys() {
  local file=$1; shift
  local fm key line rest
  fm="$(extract_frontmatter "$file")"
  [ -n "$fm" ] || { echo "no frontmatter: $file"; return 1; }
  for key in "$@"; do
    line="$(printf '%s\n' "$fm" | grep -E "^${key}:" | head -n1)" \
      || { echo "missing key '$key': $file"; return 1; }
    rest="${line#"${key}":}"
    rest="${rest# }"
    if [ -z "$rest" ] || [ "$rest" = "|" ] || [ "$rest" = ">" ]; then
      # Block scalar or empty inline value: require an indented
      # continuation line so the key is not silently empty.
      printf '%s\n' "$fm" | grep -A1 -E "^${key}:" | tail -n +2 \
        | grep -qE '^[[:space:]]+[^[:space:]]' \
        || { echo "empty value for '$key': $file"; return 1; }
    fi
  done
}

# --- exact component counts (NFR-1) ---------------------------------------

@test "exactly 9 command markdown files" {
  run bash -c "ls '$PLUGIN_ROOT'/commands/*.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 9 ]
}

@test "exactly 13 agent markdown files" {
  run bash -c "ls '$PLUGIN_ROOT'/agents/*.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 13 ]
}

@test "exactly 23 skills (skills/*/SKILL.md)" {
  run bash -c "ls '$PLUGIN_ROOT'/skills/*/SKILL.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 23 ]
}

@test "every skill directory contains a SKILL.md" {
  for dir in "$PLUGIN_ROOT"/skills/*/; do
    [ -f "${dir}SKILL.md" ] || { echo "missing SKILL.md: $dir"; return 1; }
  done
}

@test "exactly 2 loose meta-guides at skills/ root, by name" {
  run bash -c "ls '$PLUGIN_ROOT'/skills/*.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 2 ]
  [ -f "$PLUGIN_ROOT/skills/SKILL-DECISION-GUIDE.md" ]
  [ -f "$PLUGIN_ROOT/skills/AI-AGENT-GUIDE.md" ]
}

# --- load integrity: frontmatter contracts (ADR-11) ------------------------

@test "every command declares description frontmatter" {
  for f in "$PLUGIN_ROOT"/commands/*.md; do
    assert_frontmatter_keys "$f" description
  done
}

@test "every command declares argument-hint frontmatter (CI parity)" {
  for f in "$PLUGIN_ROOT"/commands/*.md; do
    assert_frontmatter_keys "$f" argument-hint
  done
}

@test "every agent declares name, description, tools, model" {
  for f in "$PLUGIN_ROOT"/agents/*.md; do
    assert_frontmatter_keys "$f" name description tools model
  done
}

@test "every SKILL.md declares name and description" {
  for f in "$PLUGIN_ROOT"/skills/*/SKILL.md; do
    assert_frontmatter_keys "$f" name description
  done
}

@test "skill frontmatter name matches its directory name" {
  for f in "$PLUGIN_ROOT"/skills/*/SKILL.md; do
    dir="$(basename "$(dirname "$f")")"
    name="$(extract_frontmatter "$f" | grep -E '^name:' | head -n1)"
    name="${name#name:}"
    name="${name# }"
    [ "$name" = "$dir" ] || { echo "skill name '$name' != dir '$dir'"; return 1; }
  done
}

@test "meta-guides at skills/ root have no frontmatter (ADR-11)" {
  for f in "$PLUGIN_ROOT"/skills/*.md; do
    [ "$(head -n1 "$f")" != "---" ] \
      || { echo "meta-guide must not have frontmatter: $f"; return 1; }
  done
}

# --- load integrity: manifests ---------------------------------------------

@test "plugin.json parses and its name matches the plugin directory" {
  manifest="$PLUGIN_ROOT/.claude-plugin/plugin.json"
  [ -f "$manifest" ]
  run jq -e . "$manifest"
  [ "$status" -eq 0 ]
  run jq -r .name "$manifest"
  [ "$output" = "$(basename "$PLUGIN_ROOT")" ]
}

@test "plugin.json carries required fields with semver version" {
  manifest="$PLUGIN_ROOT/.claude-plugin/plugin.json"
  run jq -e '.name and .description and .version and .author.name
             and .homepage and .repository and .license
             and (.keywords | length > 0)' "$manifest"
  [ "$status" -eq 0 ]
  run jq -e '.version | test("^[0-9]+\\.[0-9]+\\.[0-9]+$")' "$manifest"
  [ "$status" -eq 0 ]
}

@test "marketplace.json parses and lists this plugin with ADR-9 source" {
  marketplace="$REPO_ROOT/.claude-plugin/marketplace.json"
  [ -f "$marketplace" ]
  run jq -e . "$marketplace"
  [ "$status" -eq 0 ]
  plugin_name="$(basename "$PLUGIN_ROOT")"
  run jq -e --arg n "$plugin_name" \
    '.plugins[] | select(.name == $n) | .source == ("./plugins/" + $n)' \
    "$marketplace"
  [ "$status" -eq 0 ]
  [ "$output" = "true" ]
}

# --- review gate: required before every finish step ------------------------

@test "review-gate command exists with description and argument-hint" {
  f="$PLUGIN_ROOT/commands/sdlc-review-gate.md"
  [ -f "$f" ]
  assert_frontmatter_keys "$f" description argument-hint
  grep -q 'skills/review-gate/SKILL.md' "$f"
  grep -q 'review_gate_check.py' "$f"
}

@test "review-gate skill, lens map, checker and six gate agents ship" {
  [ -f "$PLUGIN_ROOT/skills/review-gate/SKILL.md" ]
  [ -f "$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md" ]
  [ -f "$PLUGIN_ROOT/skills/review-gate/scripts/review_gate_check.py" ]
  for r in fr-nfr code security performance architecture qa-ops; do
    [ -f "$PLUGIN_ROOT/agents/gate-$r-reviewer.md" ] \
      || { echo "missing gate-$r-reviewer"; return 1; }
  done
}

@test "lens map links resolve and names the implementer and finish steps" {
  lens="$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md"
  dir="$(dirname "$lens")"
  while read -r link; do
    [ -e "$dir/$link" ] || { echo "dangling link: $link"; return 1; }
  done < <(grep -o '](\.\./[^)]*)' "$lens" | sed 's/^](//; s/)$//')
  grep -q 'php-implementer' "$lens"
  grep -q 'sdlc-finish-pr' "$lens"
  grep -q 'fr-nfr-gate.sh' "$lens"
  for r in fr-nfr code security performance architecture qa-ops; do
    grep -q "^### $r\$" "$lens" || { echo "no row for $r"; return 1; }
  done
}

@test "finish-pr requires the review gate check before final status" {
  f="$PLUGIN_ROOT/commands/sdlc-finish-pr.md"
  grep -q 'review-gate skill' "$f"
  grep -q 'review_gate_check.py" check --record' "$f"
  grep -q 'review-gate BLOCKED' "$f"
  grep -q 'review_gate_check.py render' "$f" || grep -q 'render --record' "$f"
  gate_line="$(grep -n 'Review gate (blocking' "$f" | head -n1 | cut -d: -f1)"
  final_line="$(grep -n '\*\*Final status\*\*' "$f" | head -n1 | cut -d: -f1)"
  [ -n "$gate_line" ] && [ -n "$final_line" ] && [ "$gate_line" -lt "$final_line" ]
}

@test "orchestrator blocks SUCCESS on the review gate" {
  f="$PLUGIN_ROOT/commands/sdlc.md"
  grep -q 'review_gate_check.py" check --record' "$f"
  grep -q 'review-gate BLOCKED' "$f"
  grep -q 'review gate PASS' "$f"
}

@test "governance block names the review gate before any finish step" {
  grep -q 'review-gate skill must pass' "$PLUGIN_ROOT/scripts/inject-governance.sh"
  run "$PLUGIN_ROOT/scripts/inject-governance.sh" "$BATS_TEST_TMPDIR"
  [ "$status" -eq 0 ]
  grep -q 'review_gate_check.py' "$BATS_TEST_TMPDIR/CLAUDE.md"
}

@test "plugin version is 0.2.0 and the changelog has its entry" {
  run jq -r .version "$PLUGIN_ROOT/.claude-plugin/plugin.json"
  [ "$output" = "0.2.0" ]
  grep -q '^### 0.2.0' "$PLUGIN_ROOT/docs/release-process.md"
}

# The setup command writes one narrow allow entry for the review-gate
# checker, so a headless finish step is not BLOCKED on a permission prompt.
# Prefix rules cannot exclude flags, so no entry may cover a merge, a push,
# a hook bypass or a gh api write.
@test "sdlc-setup: allowlist is narrow and the same in the command and docs" {
  local f want got
  want="$(grep -E '^ +"Bash\(' "$PLUGIN_ROOT/commands/sdlc-setup.md" |
    grep -v python3 | tr -d ' ,')"
  [ -n "$want" ]
  for f in docs/permissions.md docs/setup-walkthrough.md; do
    got="$(grep -E '^ +"Bash\(' "$PLUGIN_ROOT/$f" | grep -v python3 | tr -d ' ,')"
    [ "$got" = "$want" ]
  done
  run grep -E 'Bash\((make|git|gh)(:| )?\*|git(commit|push|merge|pull|fetch|config)[:)]|gh(api|issuecreate|prmerge|prcreate|predit|prcomment|secret|release|workflow)' <<<"$want"
  [ "$status" -eq 1 ]
}

@test "sdlc-setup: the make targets that write to GitHub stay out of the allowlist" {
  local f text key
  for f in commands/sdlc-setup.md docs/permissions.md; do
    text="$(tr '\n' ' ' <"$PLUGIN_ROOT/$f" | tr -s ' ')"
    for key in post_review_findings fr_nfr_gate ai_review_loop; do
      grep -qE "(Leave out the values of|So are the targets of)[^.]*(\.[a-z_]+[^.]*)*make\.$key" <<<"$text"
    done
    run grep -E '^ +"Bash\(make [^)]*(post|fr.nfr|ai.review)' "$PLUGIN_ROOT/$f"
    [ "$status" -eq 1 ]
  done
}

@test "sdlc-setup: allowlist carries a narrow review_gate_check.py entry, no blanket python3" {
  local cmd="$PLUGIN_ROOT/commands/sdlc-setup.md"
  grep -qF 'Bash(python3 <root>/skills/review-gate/scripts/review_gate_check.py:*)' "$cmd"
  grep -qF 'Bash(python3 \"<root>/skills/review-gate/scripts/review_gate_check.py\":*)' "$cmd"
  grep -qF '.claude/settings.local.json' "$cmd"
  # every python3 allow entry (a JSON array line) names the checker, in the
  # command and in the docs: never a blanket python3 rule
  local f
  for f in "$cmd" "$PLUGIN_ROOT/docs/permissions.md" "$PLUGIN_ROOT/docs/setup-walkthrough.md"; do
    if grep -E '^ *"Bash\(python3' "$f" | grep -qv 'skills/review-gate/scripts/review_gate_check.py'; then
      echo "blanket python3 allow entry in $f"
      return 1
    fi
  done
}

# --- review gate: reuse rule, target identity, record write scope -----------

@test "review-gate rules: reuse-first and target identity in every plugin text" {
  local f
  for f in commands/sdlc-finish-pr.md commands/sdlc-review-gate.md commands/sdlc.md \
           skills/review-gate/references/plugin-lenses.md; do
    grep -qi 'reuse' "$PLUGIN_ROOT/$f" || { echo "no reuse rule in $f"; return 1; }
    grep -qF 'branch <name>' "$PLUGIN_ROOT/$f" || { echo "no target identity in $f"; return 1; }
    grep -qF 'PR #<n>' "$PLUGIN_ROOT/$f" || { echo "no PR target in $f"; return 1; }
  done
  grep -q 'spend no round' "$PLUGIN_ROOT/commands/sdlc-finish-pr.md"
}

@test "review-gate command allows Write for the record under the git dir" {
  local f="$PLUGIN_ROOT/commands/sdlc-review-gate.md"
  grep -E '^allowed-tools:' "$f" | grep -q '"Write"'
  grep -qF 'the only path this command' "$f"
  grep -qF 'review-gate/' "$f"
}

@test "architecture records the ADR-6 review-gate amendment and the finish-prerequisite ADR" {
  local a="$BATS_TEST_DIRNAME/../../../specs/autonomous/2026-06-09-php-backend-sdlc-plugin/architecture.md"
  [ -f "$a" ]
  grep -q 'Amendment (2026-12-22, review gate)' "$a"
  grep -q 'settings.local.json' "$a"
  grep -q 'ADR-12 — Review gate is a finish prerequisite' "$a"
  grep -q '2026-12-20-review-gate-design.md' "$a"
}
