#!/usr/bin/env bats
# Component-count + load-integrity tests (NFR-1).
#
# Asserts the exact install-cache layout — 11 commands / 13 agents /
# 87 skills + 2 loose meta-guides / 4 workflows — so the suite fails when any
# component file is removed or added. Also checks the load-integrity
# invariants the CI frontmatter-check and manifest-validate jobs
# enforce, so a broken component is caught locally before push.
#
# `claude plugin` listing smoke (NFR-1): after
# `claude plugin install react-frontend-sdlc@vilnacrm-plugins`, the
# `/plugin` manager must list all 11 commands, 13 agents, 87 skills and
# 4 workflows;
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
    if [ -z "$rest" ] || [ "$rest" = "|" ] || [ "$rest" = ">" ] \
       || [ "$rest" = ">-" ] || [ "$rest" = "|-" ]; then
      # Block scalar or empty inline value: require an indented
      # continuation line so the key is not silently empty.
      printf '%s\n' "$fm" | grep -A1 -E "^${key}:" | tail -n +2 \
        | grep -qE '^[[:space:]]+[^[:space:]]' \
        || { echo "empty value for '$key': $file"; return 1; }
    fi
  done
}

# --- exact component counts (NFR-1) ---------------------------------------

@test "exactly 11 command markdown files" {
  run bash -c "ls '$PLUGIN_ROOT'/commands/*.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 11 ]
}

@test "exactly 13 agent markdown files" {
  run bash -c "ls '$PLUGIN_ROOT'/agents/*.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 13 ]
}

@test "exactly 87 skills (skills/*/SKILL.md)" {
  run bash -c "ls '$PLUGIN_ROOT'/skills/*/SKILL.md | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 87 ]
}

@test "exactly 4 workflow scripts (workflows/*.js)" {
  run bash -c "ls '$PLUGIN_ROOT'/workflows/*.js | wc -l"
  [ "$status" -eq 0 ]
  [ "$output" -eq 4 ]
  for f in "$PLUGIN_ROOT"/workflows/*.js; do
    head -n1 "$f" | grep -q '^export const meta = {' \
      || { echo "workflow must open with an export const meta literal: $f"; return 1; }
  done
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

# --- review gate (required, blocking before any finish) ----------------------

@test "review-gate: skill, checker, record format, lens map, six gate agents and the command ship" {
  [ -f "$PLUGIN_ROOT/skills/review-gate/SKILL.md" ]
  [ -f "$PLUGIN_ROOT/skills/review-gate/scripts/review_gate_check.py" ]
  [ -f "$PLUGIN_ROOT/skills/review-gate/references/record-format.md" ]
  [ -f "$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md" ]
  for r in fr-nfr code security performance architecture qa-ops; do
    [ -f "$PLUGIN_ROOT/agents/gate-$r-reviewer.md" ] || { echo "missing gate-$r-reviewer"; return 1; }
  done
  [ -f "$PLUGIN_ROOT/commands/fe-sdlc-review-gate.md" ]
}

@test "review-gate: every relative link in the lens map resolves" {
  f="$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md"
  for l in $(grep -o '](\.\./[^)#]*' "$f" | sed 's/^](//'); do
    [ -e "$(dirname "$f")/$l" ] || { echo "broken link: $l"; return 1; }
  done
}

@test "review-gate: the lens map names all six roles, the implementer and the accessibility gate" {
  f="$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md"
  for r in fr-nfr code security performance architecture qa-ops; do
    grep -q "^| \`$r\` |" "$f" || { echo "missing role row: $r"; return 1; }
  done
  grep -q 'react-implementer' "$f"
  grep -q 'fr-nfr-gate' "$f"
  grep -qi 'accessibility gate stays in force' "$f"
}

@test "review-gate: /fe-sdlc-finish-pr requires the gate and its checker before SUCCESS" {
  f="$PLUGIN_ROOT/commands/fe-sdlc-finish-pr.md"
  grep -q 'review-gate/SKILL.md' "$f"
  grep -q 'review_gate_check.py\" check --record' "$f"
  grep -q 'review_gate_check.py\" render --record\|(`render --record' "$f"
  grep -q 'review_gate <d>/5' "$f"
  tr '\n' ' ' <"$f" | tr -s ' ' | grep -q '5 rounds in total'
  grep -q -- '--head "\$(git rev-parse HEAD)"' "$f"
  grep -q '## Review gate' "$f"
  grep -q 'review gate PASS on the head' "$f"
  grep -q 'review gate BLOCKED' "$f"
  # the gate step comes after the final-status sensor step
  [ "$(grep -n '^5\. \*\*Final status' "$f" | cut -d: -f1)" -lt "$(grep -n '^6\. \*\*Review gate' "$f" | cut -d: -f1)" ]
}

@test "review-gate: /fe-sdlc cannot report SUCCESS without the gate" {
  f="$PLUGIN_ROOT/commands/fe-sdlc.md"
  grep -q 'review gate PASS on the head' "$f"
  grep -q 'review_gate_check.py\" check --record' "$f"
  grep -q 'review_gate:' "$f"
  grep -q 'ESCALATED, never SUCCESS' "$f"
}

@test "review-gate: the standalone command runs the skill, the checker and render" {
  f="$PLUGIN_ROOT/commands/fe-sdlc-review-gate.md"
  grep -q '^description:' "$f"
  grep -q '^argument-hint:' "$f"
  grep -q 'review_gate_check.py\" check --record' "$f"
  grep -q 'review_gate_check.py\" render --record' "$f"
  grep -q 'react-implementer' "$f"
}

@test "review-gate: finishing workflows require the gate (pr-until-green runs it, feature checks it)" {
  grep -q "review-gate/SKILL.md" "$PLUGIN_ROOT/workflows/fe-sdlc-pr-until-green.js"
  grep -q "review_gate_check.py" "$PLUGIN_ROOT/workflows/fe-sdlc-pr-until-green.js"
  grep -q "review_gate" "$PLUGIN_ROOT/workflows/fe-sdlc-feature.js"
}

@test "review-gate: the mandatory accessibility gate is still documented alongside it" {
  grep -q 'accessibility' "$PLUGIN_ROOT/commands/fe-sdlc-review-gate.md"
  grep -q 'Mandatory accessibility gate' "$PLUGIN_ROOT/scripts/inject-governance.sh"
}

# The setup command writes one narrow allow entry for the review-gate
# checker, so a headless finish step is not BLOCKED on a permission prompt.
@test "fe-sdlc-setup: allowlist carries a narrow review_gate_check.py entry, no blanket python3" {
  local cmd="$PLUGIN_ROOT/commands/fe-sdlc-setup.md"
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

@test "review-gate: ONE round rule — 5 rounds per PR by the record's round, never reset, no round 6 — in every place" {
  for f in commands/fe-sdlc-finish-pr.md commands/fe-sdlc.md commands/fe-sdlc-review-gate.md docs/workflows.md docs/sdlc-loop.md; do
    tr '\n' ' ' <"$PLUGIN_ROOT/$f" | tr -s ' ' | grep -qiE '5 rounds (per|for this) (PR|target)|5 rounds in total|rounds? 6|round 6' \
      || { echo "no 5-round rule in $f"; return 1; }
  done
  ! grep -rn 'maxReviewGateRounds' "$PLUGIN_ROOT/workflows" "$PLUGIN_ROOT/docs" "$PLUGIN_ROOT/commands"
  ! grep -rn 'review_gate iteration <d>' "$PLUGIN_ROOT/commands" "$PLUGIN_ROOT/docs"
  grep -q 'REVIEW_GATE_MAX_ROUNDS = 5' "$PLUGIN_ROOT/workflows/fe-sdlc-pr-until-green.js"
}

@test "review-gate: the stage-4 record is the zero-findings review-stage record, never a review-gate record" {
  grep -q 'zero-findings review-stage record' "$PLUGIN_ROOT/commands/fe-sdlc.md"
  ! grep -rn 'zero-findings review-gate record\|zero-findings review/a11y-gate record' "$PLUGIN_ROOT" --include='*.md' --include='*.js' --exclude-dir=tests
}

@test "review-gate: plugin lens map carries the Checker command, exactly the allowlisted quoted form" {
  f="$PLUGIN_ROOT/skills/review-gate/references/plugin-lenses.md"
  grep -qx '## Checker command' "$f"
  grep -qxF 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/review-gate/scripts/review_gate_check.py"' "$f"
}

@test "review-gate: every render call site passes --head" {
  for f in commands/fe-sdlc-review-gate.md commands/fe-sdlc-finish-pr.md workflows/fe-sdlc-pr-until-green.js; do
    grep -h 'render --record' "$PLUGIN_ROOT/$f" | grep -qF -- '--head' || { echo "render without --head in $f"; return 1; }
    ! grep -h 'render --record' "$PLUGIN_ROOT/$f" | grep -vF -- '--head' | grep -q 'review_gate_check.py'
  done
}

@test "setup docs: python3 >= 3.10 is a prerequisite and a release changelog gap is declared" {
  grep -q 'python3` ≥ 3.10' "$PLUGIN_ROOT/README.md"
  grep -q 'gate-python' "$PLUGIN_ROOT/scripts/setup-preflight.sh"
  grep -q 'Changelog entries for 0.2.0 to 0.5.0 were not recorded' "$PLUGIN_ROOT/docs/release-process.md"
}

@test "fe-sdlc-setup: allowlist is narrow and the same in the command and docs" {
  local root="$BATS_TEST_DIRNAME/.." f want got
  want="$(grep -E '^ +"Bash\(' "$root/commands/fe-sdlc-setup.md" | grep -v python3 | tr -d ' ,')"
  [ -n "$want" ]
  for f in docs/permissions.md docs/setup-walkthrough.md; do
    got="$(grep -E '^ +"Bash\(' "$root/$f" | grep -v python3 | tr -d ' ,')"
    [ "$got" = "$want" ]
  done
  run grep -E 'Bash\((make|git|gh|bun|pnpm|npm|bmalph)(:| )?\*|git(commit|push|merge|pull|fetch|config)[:)]|gh(api|issuecreate|issueedit|prmerge|prcreate|predit|prcomment|secret|release|workflow)' <<<"$want"
  [ "$status" -eq 1 ]
}
