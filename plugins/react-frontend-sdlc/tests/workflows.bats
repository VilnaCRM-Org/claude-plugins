#!/usr/bin/env bats
# Tests for workflows/*.js — the plugin's Workflow-tool orchestration scripts.
#
# Claude Code evaluates a workflow as a top-level-await script with agent(),
# parallel(), pipeline(), phase(), log(), workflow(), args and budget in scope.
# tests/lib/workflow-harness.mjs reproduces that contract in node with
# scripted agent replies (tests/fixtures/workflows/*.json), so every loop,
# counter and escalation path is pinned without a model in the loop.

setup() {
  PLUGIN_ROOT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  HARNESS="$BATS_TEST_DIRNAME/lib/workflow-harness.mjs"
  FX="$BATS_TEST_DIRNAME/fixtures/workflows"
  WF="$PLUGIN_ROOT/workflows"
  command -v node >/dev/null || skip "node is required for the workflow harness"
}

run_wf() { # <workflow-file> <scenario-file>
  run node "$HARNESS" "$WF/$1" "$FX/$2"
}

# --- contract every workflow file must meet ----------------------------------

@test "every workflow exports a meta literal whose name equals the file name and carries a description" {
  for f in "$WF"/*.js; do
    run node "$HARNESS" "$f" /dev/null
    name="$(basename "$f" .js)"
    echo "$output" | jq -e --arg n "$name" '.meta.name == $n and (.meta.description | length > 40) and (.meta.phases | length > 0)' >/dev/null \
      || { echo "meta contract failed for $f: $output"; return 1; }
  done
}

@test "every workflow parses as a Claude Code workflow script (no TypeScript, no Date.now / Math.random)" {
  for f in "$WF"/*.js; do
    ! grep -nE 'Date\.now\(|Math\.random\(|new Date\(\)' "$f" || { echo "non-deterministic call in $f"; return 1; }
    ! grep -nE '^\s*(interface |type [A-Z][A-Za-z]* =)' "$f" || { echo "TypeScript syntax in $f"; return 1; }
    ! grep -nE '\$\{CLAUDE_PLUGIN_ROOT\}' "$f" || { echo "$f interpolates CLAUDE_PLUGIN_ROOT inside JavaScript; use \$CLAUDE_PLUGIN_ROOT in the shell text"; return 1; }
  done
}

@test "every plugin agent a workflow dispatches exists under agents/" {
  for f in "$WF"/*.js; do
    for a in $(grep -oE "react-frontend-sdlc:[a-z-]+" "$f" | sed 's/react-frontend-sdlc://' | sort -u); do
      [ -f "$PLUGIN_ROOT/agents/$a.md" ] || [ -f "$WF/$a.js" ] \
        || { echo "$f references react-frontend-sdlc:$a but neither agents/$a.md nor workflows/$a.js exists"; return 1; }
    done
  done
}

@test "every plugin script a workflow invokes exists under scripts/" {
  for f in "$WF"/*.js; do
    for s in $(grep -oE 'scripts/[a-z-]+\.sh' "$f" | sort -u); do
      [ -f "$PLUGIN_ROOT/$s" ] || { echo "$f references $s which does not exist"; return 1; }
    done
  done
}

# --- fe-sdlc-pr-until-green ------------------------------------------------------

@test "pr-until-green: GATE runs the FR/NFR gate on the PR head, publishes its fixes, re-gates the new head, then finishes" {
  run_wf fe-sdlc-pr-until-green.js pug-gate.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.gate == 2'
  echo "$output" | jq -r '.calls[].label' >"$BATS_TEST_TMPDIR/labels"
  diff <(cat "$BATS_TEST_TMPDIR/labels") <(printf '%s\n' pr-state workflow:react-frontend-sdlc:fe-sdlc-fr-nfr-review 'publish gate 1' pr-state workflow:react-frontend-sdlc:fe-sdlc-fr-nfr-review pr-state 'review-gate 1/5')
  echo "$output" | jq -e '.calls[1].args == {"pr":7,"head":"aaaa111"} and .calls[4].args == {"pr":7,"head":"bbbb222"}'
  echo "$output" | jq -e '.calls[2].prompt | contains("FR/NFR gate fixes") and contains("never pass --no-verify")'
}

@test "pr-until-green: an escalated FR/NFR gate escalates the PR — the gate is never skipped" {
  run_wf fe-sdlc-pr-until-green.js pug-gate-escalated.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("FR/NFR gate escalated on head aaaa111") and contains("cannot be skipped")) and .result.gate.requirement_source == "none"'
  echo "$output" | jq -e '[.calls[] | select(.label | test("^(publish|request)"))] | length == 0'
}

@test "pr-until-green: a gate that never turns green is bounded by maxGateRounds" {
  run_wf fe-sdlc-pr-until-green.js pug-gate-exhausted.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.gate == 3 and (.result.escalation | contains("still failure on head aaaa111 after 3 gate rounds") and contains("gate 3/3"))'
  echo "$output" | jq -e '[.calls[] | select(.label == "workflow:react-frontend-sdlc:fe-sdlc-fr-nfr-review")] | length == 3'
}

@test "pr-until-green: a READY snapshot without a green FR/NFR gate is a contradiction, never SUCCESS" {
  run_wf fe-sdlc-pr-until-green.js pug-ready-without-gate.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("contradicting facts") and contains("BMAD FR/NFR Review Gate green on the head"))'
}

@test "pr-until-green: a sensor payload without fr_nfr is malformed and blocks" {
  echo '{"args":"7","replies":[{"match":"^pr-state$","reply":{"verdict":"READY","next":"x","pr":7,"head":"aaaa111","ci":{"status":"green","failing":[],"pending":[], "missing": []},"unresolved":{"total":0},"reviewers":[],"notes":[]}}]}' >"$BATS_TEST_TMPDIR/no-gate-field.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/no-gate-field.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("malformed sensor payload") and contains("fr_nfr.status"))'
}

@test "pr-until-green: a READY snapshot runs the snapshot and the review gate, then ends SUCCESS" {
  run_wf fe-sdlc-pr-until-green.js pug-ready.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and (.calls | length == 2) and (.calls[0].prompt | contains("--pr 7 --reviewers coderabbit,cubic")) and .result.review_gate.result == "PASS"'
}

@test "pr-until-green: fix → publish → request → wait → ready drives the full loop in order" {
  run_wf fe-sdlc-pr-until-green.js pug-full-loop.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 1 and .result.counters.request == 1'
  echo "$output" | jq -r '.calls[].label' >"$BATS_TEST_TMPDIR/labels"
  diff <(cat "$BATS_TEST_TMPDIR/labels") <(printf '%s\n' pr-state 'ci-fixer 1/5' 'pr-comment-resolver 1/5' 'publish 1' pr-state 'request 1' 'wait 120s' 'wait 540s' 'review-gate 1/5')
  echo "$output" | jq -e '.calls[1].agentType == "react-frontend-sdlc:ci-fixer" and .calls[2].agentType == "react-frontend-sdlc:pr-comment-resolver"'
  echo "$output" | jq -e '.calls[0].prompt | contains("--pr 7 --reviewers coderabbit,cubic")'
  echo "$output" | jq -e '.calls[5].prompt | contains("request-ai-reviews.sh\" --pr 7 --reviewers coderabbit,cubic")'
  echo "$output" | jq -e '.calls[7].prompt | contains("--wait-seconds 540 --interval-seconds 60 --wait-verdicts WAIT")'
}

@test "pr-until-green: the publish agent is told to keep hooks, cite the task number and never force-push" {
  run_wf fe-sdlc-pr-until-green.js pug-full-loop.json
  echo "$output" | jq -e '.calls[3].prompt | (contains("never pass --no-verify") and contains("(#N)") and contains("Never force-push"))'
}

@test "pr-until-green: BLOCKED escalates with the canonical block" {
  run_wf fe-sdlc-pr-until-green.js pug-blocked.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("=== SDLC ESCALATION ===") and contains("stage: pr-until-green") and contains("PR is MERGED"))'
}

@test "pr-until-green: the fix budget is bounded at 5 rounds" {
  run_wf fe-sdlc-pr-until-green.js pug-fix-exhausted.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.fix == 5 and (.result.escalation | contains("fix budget exhausted"))'
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("publish"))] | length == 5'
}

@test "pr-until-green: a reviewer that never reviews after 3 requests is dropped with a degrade note, never passed silently" {
  run_wf fe-sdlc-pr-until-green.js pug-silent-reviewer.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and .result.counters.request == 3'
  echo "$output" | jq -e '.result.degrade_notes | any(contains("did not review head") and contains("reported as missing, not passed"))'
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("request"))] | length == 3'
}

@test "pr-until-green: inside the CodeRabbit interval it waits through REQUEST verdicts instead of re-mentioning" {
  run_wf fe-sdlc-pr-until-green.js pug-coderabbit-interval.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT"'
  echo "$output" | jq -e '.calls[2].prompt | contains("--wait-verdicts WAIT,REQUEST")'
  echo "$output" | jq -e '.result.degrade_notes | any(contains("cubic: status-check bot"))'
}

# --- fe-sdlc-review-panel ----------------------------------------------------------

@test "review-panel: an invalid profile escalates before any lens runs" {
  run_wf fe-sdlc-review-panel.js rp-scope-blocked.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.calls | length == 1) and (.result.escalation | contains("run /fe-sdlc-setup"))'
}

@test "review-panel: lenses fan out, findings are verified by three refuters, fixes dispatch, and the panel converges" {
  run_wf fe-sdlc-review-panel.js rp-converges.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and .result.iterations == 2 and .result.confirmed_total == 1'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:accessibility-auditor")] | length == 8'
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("verify:"))] | length == 3'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:react-implementer")] | length == 1'
  echo "$output" | jq -e '.result.degrade_notes | any(contains("dynamic_a11y_testing"))'
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("skills:"))][0].prompt | contains("frontend-component-development/SKILL.md")'
}

@test "review-panel: a finding refuted by the majority is dropped and the panel exits clean" {
  run_wf fe-sdlc-review-panel.js rp-all-refuted.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.iterations == 1 and .result.confirmed_total == 0'
  echo "$output" | jq -e '[.calls[] | select(.label == "fr-nfr-reviewer")] | length == 1 and (.[0].prompt | contains("the PR description and its linked issues") and contains("baseline NFR catalog"))'
}

# --- fe-sdlc-feature -----------------------------------------------------------------

@test "feature: every story prompt carries the component-first UI order (UI kit → Storybook → composition)" {
  run_wf fe-sdlc-feature.js feat-happy.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:react-implementer")] | length > 0 and all(.prompt | contains("work component-first") and contains("when Storybook is available") and contains("SKIPPED: storybook") and (index("reuse UI-kit components") < index("build every missing component")) and (index("build every missing component") < index("before any page or feature uses it")) and (index("before any page or feature uses it") < index("then compose the page/feature from those components")))'
}

@test "feature: a failed setup check halts with the /fe-sdlc-setup instruction" {
  run_wf fe-sdlc-feature.js feat-setup-fails.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.stage == "setup-check" and (.result.escalation | contains("run /fe-sdlc-setup"))'
}

@test "feature: stories fan out, QA FAIL loops back to implement, and the nested workflows finish the PR" {
  run_wf fe-sdlc-feature.js feat-happy.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and .result.counters.qa_loops == 1 and .result.pr == "https://github.com/acme/stub-frontend/pull/7"'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:react-implementer")] | length == 6'
  echo "$output" | jq -e '[.calls[] | select(.label == "workflow:react-frontend-sdlc:fe-sdlc-review-panel")] | length == 2'
  echo "$output" | jq -e '[.calls[] | select(.label == "workflow:react-frontend-sdlc:fe-sdlc-pr-until-green")][0].args == {"pr":7,"reviewers":"coderabbit,cubic"}'
  echo "$output" | jq -e '[.calls[] | select(.label == "workflow:react-frontend-sdlc:fe-sdlc-fr-nfr-review")] | length == 2 and (.[0].args == {"slug":"currency-field"})'
  echo "$output" | jq -e '.result.degrade_notes | any(contains("findings count unknown"))'
  echo "$output" | jq -e '.phases == ["Setup check","Resolve plan","Implement","Implement","Review","FR/NFR gate","QA","Implement","Implement","Review","FR/NFR gate","QA","Finish PR"]'
}

@test "feature: an escalated FR/NFR gate stops the feature before QA and names the gate stage" {
  run_wf fe-sdlc-feature.js feat-gate-escalated.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.stage == "fr-nfr-gate" and (.result.escalation | contains("FR/NFR gate escalated") and contains("read its escalation block")) and (.result.gate.escalation | contains("no BMAD spec bundle exists"))'
  echo "$output" | jq -e '.phases == ["Setup check","Resolve plan","Implement","Implement","Review","FR/NFR gate"]'
  echo "$output" | jq -e '[.calls[] | select(.label == "qa-visual-tester")] | length == 0'
}

@test "feature: when the nested workflow cannot be resolved it escalates with the manual commands" {
  run_wf fe-sdlc-feature.js feat-no-nested.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("/react-frontend-sdlc:fe-sdlc-review-panel"))'
}

# --- fe-sdlc-fr-nfr-review ------------------------------------------------------------

@test "fr-nfr-review: an invalid profile escalates before the gate runs" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-scope-blocked.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.calls | length == 1) and (.result.escalation | contains("stage: fr-nfr-review") and contains("run /fe-sdlc-setup"))'
}

@test "fr-nfr-review: a named spec bundle that does not exist escalates — the gate is never skipped" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-no-specs.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.iterations == 0 and (.calls | length == 1) and (.result | has("skipped") | not)'
  echo "$output" | jq -e '.result.escalation | contains("specs/ghost/") and contains("/fe-sdlc-plan")'
  echo "$output" | jq -e '.calls[0].prompt | contains("specs/ghost/")'
}

@test "fr-nfr-review: without a spec bundle the PR description and linked issues are the requirement source and the gate runs" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-pr-source.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.specs == null and .result.pr == 7 and .result.requirement_source == "PR #7 description + issue(s) #12"'
  echo "$output" | jq -e '.calls[0].prompt | contains("Pull request: PR #7") and contains("non-blank BODY") and contains("title-only issue is no requirement source")'
  echo "$output" | jq -e '.calls[1].prompt | contains("fr-nfr-gate.sh\" --pr 7 --impact-context '"'"'currency field with two-decimal validation'"'"'") and (contains("--spec-path") | not) and contains("no BMAD spec bundle") and contains("baseline NFR catalog")'
}

@test "fr-nfr-review: a malformed --pr value escalates instead of borrowing its trailing digits" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-bad-pr.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.calls | length == 0) and (.result.escalation | contains("malformed --pr value \"repo/pull/456-invalid123\""))'
}

@test "fr-nfr-review: a change with no spec bundle, no PR description and no linked issue escalates as untraceable" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-no-source.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.requirement_source == "none" and .result.status_posted == true and (.calls | length == 2)'
  echo "$output" | jq -e '.calls[1].label == "record-no-source" and (.calls[1].prompt | contains("fr-nfr-gate.sh\" --pr 7 exactly once"))'
  echo "$output" | jq -e '.result.escalation | contains("no requirement source") and contains("mandatory for every PR") and contains("Closes #N")'
}

@test "fr-nfr-review: --head pins the run to the PR head; a mismatched or dirty checkout escalates before any gate run" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-head-mismatch.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.calls[0].prompt | contains("must equal bbbb2222cccc") and contains("git status --porcelain")'
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.calls | length == 1) and (.result.escalation | contains("not at PR head bbbb222") and contains("resolve the blocking cause"))'
}

@test "fr-nfr-review: findings are fixed by react-implementer, the reviewer resumes from the ledger, and the loop exits on new_findings=0 PASS" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-converges.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.skipped == false and .result.iterations == 2 and .result.specs == "specs/alpha-login/" and (.result.fixed | length == 2)'
  echo "$output" | jq -r '.calls[].label' >"$BATS_TEST_TMPDIR/labels"
  diff <(cat "$BATS_TEST_TMPDIR/labels") <(printf '%s\n' scope 'fr-nfr-reviewer 1/5' 'fix:src/modules/alpha' 'fix:tests/unit/modules' 'fr-nfr-reviewer 2/5')
  echo "$output" | jq -e '.phases == ["Scope","Gate","Fix","Gate"]'
  echo "$output" | jq -e '.calls[1].agentType == "react-frontend-sdlc:fr-nfr-reviewer" and .calls[2].agentType == "react-frontend-sdlc:react-implementer"'
  echo "$output" | jq -e '.calls[0].prompt | contains("use \"origin/main\"") and contains("specs/alpha-login/")'
  echo "$output" | jq -e '.calls[1].prompt | contains("No prior ledger") and contains("fr-nfr-gate.sh") and contains("run it exactly once") and contains("Edit nothing")'
  echo "$output" | jq -e '.calls[2].prompt | contains("FR-2") and contains("Never suppress a finding") and contains("Run no git")'
  echo "$output" | jq -e '.calls[4].prompt | contains("iteration 1: new_findings=2 verdict=FAIL findings=[FR-2: validation error not announced; NFR-3: negative case untested]")'
  echo "$output" | jq -e '.result.ledger | length == 2 and .[1].new_findings == 0'
}

@test "fr-nfr-review: the gate loop is bounded at 5 iterations and escalates with the canonical block" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-exhausted.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.iterations == 5 and (.result.escalation | contains("iteration: 5/5") and contains("5 gate iterations still report findings") and contains("FR-2"))'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:fr-nfr-reviewer")] | length == 5'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:react-implementer")] | length == 5'
  echo "$output" | jq -e '.logs | any(contains("not converging"))'
}

@test "fr-nfr-review: a gate run without a findings count consumes one iteration and is re-run once, twice in a row escalates" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-transport.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and .result.iterations == 2 and (.result.degrade_notes | any(contains("findings count unknown")))'
  echo "$output" | jq -e '[.calls[] | select(.agentType == "react-frontend-sdlc:react-implementer")] | length == 0'
  run_wf fe-sdlc-fr-nfr-review.js fnr-transport-twice.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.iterations == 2 and (.result.escalation | contains("2 consecutive iterations"))'
}

@test "fr-nfr-review: a FAIL verdict without an actionable finding escalates instead of looping or passing" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-fail-no-findings.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.iterations == 1 and (.result.escalation | contains("no actionable finding") and contains("manual evidence absent"))'
}

@test "fr-nfr-review: a SKIPPED runner reported with verdict DEGRADED gets the runner remedy, not the missing-source one" {
  echo '{"args":"alpha-login","replies":[{"match":"^scope$","reply":{"profile_valid":true,"blocked":null,"base":"origin/main","files":["src/a.tsx"],"specs_present":true,"slug":"alpha-login","spec_files":["prd.md"],"pr":null,"pr_requirements":false,"summary":"x"}},{"match":"^fr-nfr-reviewer ","reply":{"status":"OK","verdict":"DEGRADED","new_findings":null,"gate_run":"SKIPPED (claude not on PATH)","note":null,"findings":[]}}]}' >"$BATS_TEST_TMPDIR/skip-degraded.json"
  run node "$HARNESS" "$WF/fe-sdlc-fr-nfr-review.js" "$BATS_TEST_TMPDIR/skip-degraded.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("restore the gate runner") and (contains("/fe-sdlc-plan") | not))'
}

@test "fr-nfr-review: each gate run is told its attempt number for the PR comment" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-converges.json
  echo "$output" | jq -e '(.calls[1].prompt | contains("--iteration 1 when null")) and (.calls[4].prompt | contains("--iteration 2 when null"))'
}

@test "fr-nfr-review: the spec path and summary reach the runner shell-quoted" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-converges.json
  echo "$output" | jq -e '.calls[1].prompt | contains("fr-nfr-gate.sh\" --spec-path '"'"'specs/alpha-login'"'"' --impact-context '"'"'login form with polite validation status'"'"'")'
}

@test "fr-nfr-review: a Scope reply that omits clean / head_matches_pr is treated as advisory, never publishable" {
  echo '{"args":"alpha-login","replies":[{"match":"^scope$","reply":{"profile_valid":true,"blocked":null,"base":"origin/main","files":["src/a.tsx"],"specs_present":true,"slug":"alpha-login","spec_files":["prd.md"],"pr":7,"pr_requirements":true,"summary":"x"}},{"match":"^fr-nfr-reviewer ","reply":{"status":"OK","verdict":"PASS","new_findings":0,"gate_run":"plugin script","note":null,"findings":[]}}]}' >"$BATS_TEST_TMPDIR/scope-missing.json"
  run node "$HARNESS" "$WF/fe-sdlc-fr-nfr-review.js" "$BATS_TEST_TMPDIR/scope-missing.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.status_posted == false and (.calls[1].prompt | contains("--advisory"))'
}

@test "fr-nfr-review: a dirty checkout or a HEAD that is not the PR head runs the gate advisory, publishing nothing" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-advisory.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and .result.status_posted == false and (.result.degrade_notes | any(contains("advisory gate run")))'
  echo "$output" | jq -e '.calls[1].prompt | contains("--advisory") and contains("advisory: it posts no status by design")'
  run_wf fe-sdlc-fr-nfr-review.js fnr-converges.json
  echo "$output" | jq -e '.result.status_posted == true and (.calls[1].prompt | contains("--advisory") | not)'
}

@test "fr-nfr-review: a manually built matrix (runner SKIPPED) never passes the mandatory gate — it escalates" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-skipped-runner.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.iterations == 1 and (.result.escalation | contains("SKIPPED (gh not on PATH)") and contains("no \"BMAD FR/NFR Review Gate\" commit status") and contains("mandatory"))'
}

@test "fr-nfr-review: a BLOCKED react-implementer and a DEGRADED reviewer both escalate" {
  run_wf fe-sdlc-fr-nfr-review.js fnr-fix-blocked.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("react-implementer BLOCKED") and contains("contradicts the design"))'
  run_wf fe-sdlc-fr-nfr-review.js fnr-degraded.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("SPECS MISSING") and contains("run /fe-sdlc-plan"))'
}

# --- review-fix regressions ------------------------------------------------------------

@test "pr-until-green: a reviewer that reviewed the head without approving escalates instead of being dropped" {
  run_wf fe-sdlc-pr-until-green.js pug-not-approved.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("coderabbit reviewed head bbbb222 and did not approve"))'
  echo "$output" | jq -e '.result.degrade_notes == []'
}

@test "pr-until-green: a READY snapshot without the full sensor payload is rejected" {
  run_wf fe-sdlc-pr-until-green.js pug-malformed-ready.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("malformed sensor payload"))'
}

@test "review-panel: a lens that returns nothing escalates instead of vanishing" {
  run_wf fe-sdlc-review-panel.js rp-missing-lens.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("lens returned no result: fr-nfr-reviewer"))'
}

@test "review-panel: a confirmed finding whose fix is incomplete is carried into the next iteration" {
  run_wf fe-sdlc-review-panel.js rp-carry.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.iterations == 3 and .result.confirmed_total == 1'
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("fix:"))] | length == 2'
  echo "$output" | jq -e '.result.triage.not_applicable[0].skill == "storybook-visual-baselines"'
}

@test "review-panel: a finding with a missing refuter vote is kept, not silently confirmed or dropped by majority" {
  run_wf fe-sdlc-review-panel.js rp-unverified.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.confirmed_total == 1'
  echo "$output" | jq -e '.logs | any(contains("kept unverified"))'
}

@test "feature: a QA SKIPPED verdict is accepted only when the profile really maps no start target" {
  run_wf fe-sdlc-feature.js feat-qa-skipped-rejected.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("returned SKIPPED although the profile maps a production-parity start target"))'
  run_wf fe-sdlc-feature.js feat-qa-skipped-accepted.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS-WITH-REPORT" and (.result.degrade_notes | any(contains("verified against the profile")))'
}

@test "feature: COMPLETE without exit_signal never marks a story done" {
  run_wf fe-sdlc-feature.js feat-incomplete-story.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.implement == 5 and (.result.escalation | contains("stories still open: 1.1"))'
}

@test "feature: a plan without a specs slug escalates before implementation" {
  run_wf fe-sdlc-feature.js feat-null-slug.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.stage == "plan"'
}

# --- review gate (mandatory, blocking before SUCCESS) -------------------------

@test "pr-until-green: READY without a PASS review gate is never SUCCESS — a BLOCKED gate escalates" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply) = {"result":"BLOCKED","head":"aaaa111000000000000000000000000000000000","rounds":5,"check_exit":1,"table":"","body_updated":false,"failing":["REVIEW_GATE_FAIL: code: verdict FAIL","REVIEW_GATE_FAIL: security: SECRET-DETAIL-TEXT leaks here","free text that is not a fail line"],"finding_ids":["security:S2","not a valid id!"]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/blocked.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/blocked.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.review == 5 and (.result.escalation | contains("review gate BLOCKED on head aaaa111") and contains("REVIEW_GATE_FAIL: code: verdict FAIL") and contains("REVIEW_GATE_FAIL: security: see the local record") and contains("security:S2") and contains("cannot be skipped") and contains("review_gate 5/5"))'
  ! echo "$output" | grep -q "SECRET-DETAIL-TEXT"
  ! echo "$output" | jq -e '.result.escalation | contains("free text that is not")' >/dev/null
}

@test "pr-until-green and feature: only documented finding ids reach a report" {
  local ids='["S1","security:S2","code:a.b_c-d",".hidden","_x","-rf","security:.x","code:-y","ABCDEFGHIJKLMNOPQRSTUVWXYZ012345","ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456"]'
  local want="finding ids: S1,security:S2,code:a.b_c-d,ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"
  jq --argjson ids "$ids" '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":1,"failing":[],"finding_ids":$ids}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/ids.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/ids.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e --arg want "$want" '.result.review_gate.failing == [$want]'
  jq --argjson ids "$ids" '.workflows["react-frontend-sdlc:fe-sdlc-pr-until-green"].review_gate.finding_ids = $ids' "$FX/feat-happy.json" >"$BATS_TEST_TMPDIR/fids.json"
  run node "$HARNESS" "$WF/fe-sdlc-feature.js" "$BATS_TEST_TMPDIR/fids.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e --arg want "$want" '.result.review_gate.failing == [$want]'
}

@test "pr-until-green: an exit 2 reply that ran no new round is not counted as one" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply) |= [(. + {"head":"bbbb111000000000000000000000000000000000"}), (. + {"result":"BLOCKED","check_exit":2,"rounds":1,"failing":["REVIEW_GATE_ERROR: x"]})]' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/no-round.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/no-round.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.review == 1'
}

@test "pr-until-green: a checker exit 2 escalates with only the first REVIEW_GATE_ERROR line and names the record" {
  local br
  for br in '\n' '\r' '\u2028' '\u2029'; do
    jq --argjson err "\"REVIEW_GATE_ERROR: record is not valid JSON${br}SECRETDETAIL\"" '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":2,"failing":["SECRETDETAIL prose","REVIEW_GATE_FAIL: code: SECRETDETAIL",$err],"finding_ids":["security:S2"]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/exit2.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/exit2.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.result == "ESCALATED" and .result.review_gate.failing == ["REVIEW_GATE_ERROR: record is not valid JSON"] and (.result.escalation | contains("review gate check exit 2 on head aaaa111") and contains("REVIEW_GATE_ERROR: record is not valid JSON") and contains("unreadable or invalid record") and (contains("no result") or contains("failing reviewers") or contains("security:S2") | not))'
    ! echo "$output" | jq -c .result | grep -q "SECRETDETAIL"
  done
  jq '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":2,"failing":["REVIEW_GATE_ERROR: \("x" * 400)"]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/long.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/long.json"
  echo "$output" | jq -e '.result.review_gate.failing[0] | length == 300'
  jq '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":2,"failing":[]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/noline.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/noline.json"
  echo "$output" | jq -e '.result.escalation | contains("no REVIEW_GATE_ERROR line returned")'
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$FX/pug-ready.json"
  echo "$output" | jq -e '[.calls[] | select(.label == "review-gate 1/5")][0].prompt | contains("check_exit = the exit code the check really returned") and (contains("check_exit 2") | not) and contains("REVIEW_GATE_ERROR line") and contains("the reuse check included") and contains("while no record file exists") and contains("Any exit code") and contains("at least 1")'
}

@test "pr-until-green: a check exit code other than 0 and 1 escalates like exit 2" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":127,"failing":["REVIEW_GATE_FAIL: code: verdict FAIL"],"finding_ids":["security:S2"]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/exit127.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/exit127.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.review_gate.failing == [] and (.result.escalation | contains("review gate check exit 127 on head aaaa111") and contains("no REVIEW_GATE_ERROR line returned"))'
}

@test "pr-until-green: exit 2, BLOCKED and a PASS without a table name the gate's head when the gate moved it" {
  local moved=bbbb222000000000000000000000000000000000 edit
  for edit in '{"result":"BLOCKED","check_exit":2,"failing":["REVIEW_GATE_ERROR: record x.json is not valid JSON"]}' '{"result":"BLOCKED","check_exit":1}' '{"table":""}'; do
    jq --arg h "$moved" --argjson e "$edit" '(.replies[] | select(.match == "^review-gate") | .reply) |= (. + $e + {head: $h})' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/movedhead.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/movedhead.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("on head bbbb222") and (contains("on head aaaa111") | not))'
  done
}

@test "pr-until-green: an escalation falls back to the sensor's head when the gate's head is not a full sha" {
  local head
  for head in '"bbbb222"' '"BBBB222000000000000000000000000000000000"' '""'; do
    jq --argjson h "$head" '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":2,"failing":[],"head":$h}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/badhead.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/badhead.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.escalation | contains("review gate check exit 2 on head aaaa111")'
  done
}

@test "pr-until-green and feature: a REVIEW_GATE_FAIL entry with a line break never carries its trailing text" {
  local br fails
  for br in '\n' '\r' '\u2028' '\u2029'; do
    fails="[\"REVIEW_GATE_FAIL: code: verdict FAIL\",\"REVIEW_GATE_FAIL: qa-ops: x${br}SECRETDETAIL\"]"
    jq --argjson f "$fails" '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":"BLOCKED","check_exit":1,"failing":$f}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/br.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/br.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.review_gate.failing == ["REVIEW_GATE_FAIL: code: verdict FAIL"]'
    ! echo "$output" | jq -c .result | grep -q "SECRETDETAIL"
    jq --argjson f "$fails" '.workflows["react-frontend-sdlc:fe-sdlc-pr-until-green"].review_gate.failing = $f' "$FX/feat-happy.json" >"$BATS_TEST_TMPDIR/fbr.json"
    run node "$HARNESS" "$WF/fe-sdlc-feature.js" "$BATS_TEST_TMPDIR/fbr.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.review_gate.failing == ["REVIEW_GATE_FAIL: code: verdict FAIL"]'
  done
}

@test "pr-until-green: a PASS whose check exit is non-zero is still BLOCKED" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply.check_exit) = 1' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/exit1.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/exit1.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED"'
}

@test "pr-until-green: a PASS without a rendered table or a written PR body is not accepted" {
  for edit in '.table = ""' '.table = "| role | verdict |"' '.body_updated = false'; do
    jq "(.replies[] | select(.match == \"^review-gate\") | .reply) |= ($edit)" "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/notable.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/notable.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("without a rendered table in the PR body"))'
  done
}

@test "pr-until-green: the review gate prompt runs the skill, the checker with --head, renders into the PR body and routes fixes to react-implementer" {
  run_wf fe-sdlc-pr-until-green.js pug-ready.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.calls[1].label == "review-gate 1/5" and (.calls[1].prompt | contains("skills/review-gate/SKILL.md") and contains("review_gate_check.py") and contains("react-implementer") and contains("--no-verify"))'
  echo "$output" | jq -e '.calls[1].prompt | contains("check --record") and contains("render --record") and contains("--head \"$(git rev-parse HEAD)\"") and contains("gh pr edit 7 --body-file") and contains("## Review gate") and contains("react-frontend-sdlc") and contains("PR #7") and contains("counts-only")'
  echo "$output" | jq -e '.calls[1].prompt | contains("mode \"delta\" with reviewed_commit") and contains("failed or had an open condition") and contains("mode \"full\"")'
  echo "$output" | jq -e '.calls[1].prompt | contains("Rounds already used for this PR: 0/5") and contains("next record has round 1") and contains("Never start round 6") and contains("this workflow may be a re-run") and contains("highest record round")'
  echo "$output" | jq -e '.calls[1].prompt | contains("Never return, log or post a security finding text")'
  echo "$output" | jq -e '.calls[1].prompt | contains("exits 1 starts no round") and contains("run no reviewer first") and contains("before anything is routed") and contains("exit 0 then passes with no push")'
  echo "$output" | jq -e '.calls[1].prompt | contains("the reviewer could not run") and contains("with no fix and no push") and contains(".rejected files of the head or its ancestors")'
  echo "$output" | jq -e '.calls[1].prompt | contains("only to starting a round") and contains("latest entry passed the check") and contains("an entry that is missing") and contains("runs again on the new head in full mode")'
  echo "$output" | jq -e '.calls[1].prompt | contains("at round 5 the run ends BLOCKED with no fix and no push") and contains("can be closed only by an owner decision that is not recorded") and contains("or when the implementer changes nothing")'
  echo "$output" | jq -e '.result.counters.review == 1'
}

@test "pr-until-green: a gate that pushed fixes moves the head, the PR is re-read and the PASS on the new head is reused without a new round" {
  jq '.replies[0].reply = [.replies[0].reply, (.replies[0].reply | .head = "cccc333")] | (.replies[] | select(.match == "^review-gate") | .reply) = [(.replies[] | select(.match == "^review-gate") | .reply | .head = "cccc333000000000000000000000000000000000" | .rounds = 2)]' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/moved.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/moved.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.review == 2 and .result.review_gate.head == "cccc333000000000000000000000000000000000" and ([.calls[] | select(.label | startswith("review-gate"))] | length == 1)'
}

@test "pr-until-green: the round count is per PR and carried across outer runs — a new head continues at the next round" {
  jq '.replies[0].reply = [.replies[0].reply, (.replies[0].reply | .head = "dddd444")] | (.replies[] | select(.match == "^review-gate") | .reply) = [{"result":"PASS","head":"cccc333000000000000000000000000000000000","rounds":2,"check_exit":0,"table":"| fr-nfr | code | security | performance | architecture | qa-ops |","body_updated":true},{"result":"PASS","head":"dddd444000000000000000000000000000000000","rounds":3,"check_exit":0,"table":"| fr-nfr | code | security | performance | architecture | qa-ops |","body_updated":true}]' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/carry.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/carry.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.review == 3 and ([.calls[] | select(.label | startswith("review-gate"))] | map(.label) == ["review-gate 1/5","review-gate 3/5"])'
  echo "$output" | jq -e '[.calls[] | select(.label == "review-gate 3/5")][0].prompt | contains("Rounds already used for this PR: 2/5") and contains("next record has round 3")'
}

@test "pr-until-green: with all 5 rounds used a moved head escalates and round 6 is never started" {
  jq '.replies[0].reply = [.replies[0].reply, (.replies[0].reply | .head = "dddd444")] | (.replies[] | select(.match == "^review-gate") | .reply) = [{"result":"PASS","head":"cccc333000000000000000000000000000000000","rounds":5,"check_exit":0,"table":"| fr-nfr | code | security | performance | architecture | qa-ops |","body_updated":true}]' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/six.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/six.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.review == 5 and (.result.escalation | contains("all 5 rounds") and contains("round 6 is never started")) and ([.calls[] | select(.label | startswith("review-gate"))] | length == 1)'
}

@test "pr-until-green: a pass at round 5 then a re-run on the same head reuses the pass (SUCCESS, no new round)" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply.rounds) = 5' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/reuse.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/reuse.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.review == 5 and ([.calls[] | select(.label | startswith("review-gate"))] | length == 1)'
  echo "$output" | jq -e '.calls[1].prompt | contains("Reuse first") and contains("On exit 0 reuse that record") and contains("spend no round") and contains("applies only when no passing record exists for the head") and contains("branch <name>")'
}

@test "pr-until-green: an agent that always reports rounds 1 cannot loop forever — ESCALATED after 5 invocations" {
  run_wf fe-sdlc-pr-until-green.js pug-gate-misreports-rounds.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.review == 5 and ([.calls[] | select(.label | startswith("review-gate"))] | length == 5) and (.result.escalation | contains("all 5 rounds"))'
}

@test "pr-until-green: a gate PASS with an abbreviated or foreign head is escalated" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply.head) = "aaaa111"' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/short.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/short.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("not a full 40-hex commit"))'
}

@test "pr-until-green: a gate that reports round 6 escalates" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply.rounds) = 6' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/r6.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/r6.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("above the cap of 5"))'
}

@test "feature: a pr-until-green SUCCESS without a review gate PASS escalates at finish-pr" {
  jq 'del(.workflows["react-frontend-sdlc:fe-sdlc-pr-until-green"].review_gate)' "$FX/feat-happy.json" >"$BATS_TEST_TMPDIR/nogate.json"
  run node "$HARNESS" "$WF/fe-sdlc-feature.js" "$BATS_TEST_TMPDIR/nogate.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.stage == "finish-pr" and (.result.escalation | contains("review gate PASS missing"))'
}

@test "feature: a finished run reports the review gate PASS from pr-until-green" {
  run_wf fe-sdlc-feature.js feat-happy.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.review_gate.result == "PASS"'
}

@test "pr-until-green: the gate prompt tells the agent to expand \$P to the absolute plugin root in the checker command" {
  run_wf fe-sdlc-pr-until-green.js pug-ready.json
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.calls[1].prompt | contains("$P expanded to the absolute plugin root in the command text") and contains("never a shell variable")'
}

@test "pr-until-green: a stray security sentence in a PASS reply never reaches the SUCCESS result" {
  jq '(.replies[] | select(.match == "^review-gate") | .reply) += {"extra":"SQL injection in handler X","failing":["SQL injection in handler X"],"finding_ids":["security:S2"]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/stray.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/stray.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.review_gate.result == "PASS" and (.result.review_gate | has("table") and has("check_exit") and (has("body_updated") | not) and (has("extra") | not))'
  ! echo "$output" | jq -c '.result' | grep -q "SQL injection"
}

@test "feature: a stray security sentence in the nested gate reply never reaches the SUCCESS result" {
  jq '.workflows["react-frontend-sdlc:fe-sdlc-pr-until-green"].review_gate += {"extra":"SQL injection in handler X","failing":["SQL injection in handler X"]}' "$FX/feat-happy.json" >"$BATS_TEST_TMPDIR/fstray.json"
  run node "$HARNESS" "$WF/fe-sdlc-feature.js" "$BATS_TEST_TMPDIR/fstray.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.review_gate.result == "PASS" and (.result.review_gate | has("table") and (has("extra") | not))'
  ! echo "$output" | jq -c '.result' | grep -q "SQL injection"
}

@test "pr-until-green: check exit 127 never counts, under PASS or FAIL, and names the next action" {
  local result
  for result in PASS FAIL; do
    jq --arg r "$result" '(.replies[] | select(.match == "^review-gate") | .reply) += {"result":$r,"check_exit":127,"failing":[]}' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/crash.json"
    run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/crash.json"
    [ "$status" -eq 0 ]
    echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("check exit 127") and contains("make the check command run"))'
  done
}

@test "pr-until-green: a PASS with no check_exit is not accepted" {
  jq 'del(.replies[] | select(.match == "^review-gate") | .reply.check_exit)' "$FX/pug-ready.json" >"$BATS_TEST_TMPDIR/absent.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/absent.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED"'
}

@test "pr-until-green: the pass that only resolves pushed fixes spends no fix round" {
  jq '.replies[0].reply |= [.[0], (.[0] | .head = "bbbb222" | .ci = {"status":"pending","failing":[],"pending":["unit testing"], "missing": []})] + .[1:]' "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/resolve.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/resolve.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 1'
  echo "$output" | jq -e '[.calls[] | select(.label == "pr-comment-resolver resolve 1/5")] | length == 1 and (.[0].prompt | contains("resolve pass after a push"))'
}

# pug-full-loop with the given snapshots ahead of its REQUEST/WAIT/READY tail; the
# resolver pushes on its first pass only.
PUG_ONE_PUSH='(.replies[] | select(.match == "^pr-comment-resolver") | .reply) |= [., (. + {push_required: false})]'
pug_snapshots() {
  jq --argjson s "$1" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])' "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/snap.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/snap.json"
  [ "$status" -eq 0 ]
}
snap() {
  jq -c --arg head "$1" --arg ci "$2" --argjson open "$3" '.replies[0].reply[0] | .head = $head | .unresolved.total = $open
    | .ci = {status: $ci, failing: (if $ci == "red" then ["unit testing"] else [] end), pending: (if $ci == "pending" then ["e2e"] else [] end), missing: []}' "$FX/pug-full-loop.json"
}

@test "pr-until-green: checks pending over several resolve passes spend no fix round" {
  pug_snapshots "[$(snap aaaa111 red 1),$(snap bbbb222 pending 1),$(snap bbbb222 pending 1),$(snap bbbb222 pending 1)]"
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 1 and ([.calls[] | select(.label == "pr-comment-resolver resolve 1/5")] | length == 3)'
}

@test "pr-until-green: a push with only a CI fix leaves the next resolve pass free" {
  pug_snapshots "[$(snap aaaa111 red 0),$(snap bbbb222 pending 1)]"
  echo "$output" | jq -e '.result.counters.fix == 1 and ([.calls[] | select(.label == "pr-comment-resolver resolve 1/5")] | length == 1)'
}

@test "pr-until-green: checks that never finish end at the wait limit" {
  jq --argjson s "[$(snap aaaa111 red 1),$(snap bbbb222 pending 1)]" "$PUG_ONE_PUSH"' | .replies[0].reply = $s' "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/stuck.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/stuck.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.counters.fix == 1 and (.result.escalation | contains("resolve budget exhausted with checks still pending: e2e"))'
}

@test "pr-until-green: the last fix round still gets its resolve passes while checks are pending" {
  local red; red="$(snap aaaa111 red 1)"
  pug_snapshots "[$red,$red,$red,$red,$red,$(snap bbbb222 pending 1),$(snap bbbb222 pending 1)]"
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 5 and ([.calls[] | select(.label == "pr-comment-resolver resolve 5/5")] | length == 2)'
}

@test "pr-until-green: a check red after the push goes to ci-fixer, then the threads are resolved" {
  pug_snapshots "[$(snap aaaa111 red 1),$(snap bbbb222 red 1),$(snap cccc333 pending 1)]"
  echo "$output" | jq -e '.result.counters.fix == 2 and ([.calls[].label] | index("ci-fixer 2/5") < index("pr-comment-resolver resolve 2/5"))'
}

@test "pr-until-green: a check that waits for resolved threads does not hold back the resolve pass" {
  local gate
  gate="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved"]')"
  jq --argjson g "$gate" "$PUG_ONE_PUSH"' | .replies[0].reply |= ([($g | .head = "aaaa111"), $g] + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = {status: "ALL-GREEN", thread_gated: [{name: "threads resolved", evidence: "waiting for resolved conversations"}]}' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/gated.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/gated.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 1 and ([.calls[] | select(.label | startswith("ci-fixer"))] | length == 1) and ([.calls[] | select(.label == "pr-comment-resolver resolve 1/5")] | length == 1)'
}

@test "pr-until-green: the resolver is told which checks count" {
  jq --argjson s "[$(snap aaaa111 red 1),$(snap bbbb222 pending 1)]" "$PUG_ONE_PUSH"' | .args = {pr: "7", requiredChecks: "unit testing,e2e"} | .replies[0].reply |= ($s + .[1:])' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/required.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/required.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '[.calls[] | select(.label | startswith("pr-comment-resolver"))] | (.[0].prompt | contains("resolving a fixed thread: unit testing,e2e,") and contains("failing: unit testing; pending: none")) and (.[1].prompt | contains("failing: none; pending: e2e"))'
}

@test "pr-until-green: a required check that has not reported yet is waited for" {
  local missing
  missing="$(snap bbbb222 pending 1 | jq -c '.ci.pending = [] | .ci.missing = ["e2e"]')"
  pug_snapshots "[$(snap aaaa111 red 1),$missing,$missing,$missing]"
  echo "$output" | jq -e '.result.counters.fix == 1 and ([.calls[] | select(.label == "pr-comment-resolver resolve 1/5")] | length == 3 and (.[0].prompt | contains("not reported yet: e2e")))'
}

@test "pr-until-green: checks turning green during a resolve pass give one more pass in the last round" {
  local red; red="$(snap aaaa111 red 1)"
  pug_snapshots "[$red,$red,$red,$red,$red,$(snap bbbb222 pending 1),$(snap bbbb222 green 1)]"
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 5 and ([.calls[] | select(.label == "pr-comment-resolver resolve 5/5")] | length == 2)'
}

@test "pr-until-green: thread_gated takes only red checks with evidence, and a gate still red waits" {
  local gate open done_
  open="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved"]')"
  done_="$(jq -c '.unresolved.total = 0' <<<"$open")"
  jq --argjson s "[$(jq -c '.head = "aaaa111"' <<<"$open"),$done_]" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = {status: "ALL-GREEN", thread_gated: [{name: "threads resolved", evidence: "unresolved conversations"}, {name: "unit testing", evidence: "x"}, {name: "other", evidence: ""}]}' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/gate2.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/gate2.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.counters.fix == 1 and .result.thread_gated == ["threads resolved"] and ([.calls[] | select(.label | startswith("ci-fixer"))] | length == 1)'
}

@test "pr-until-green: resolve passes and reviewer polls count apart" {
  pug_snapshots "[$(snap aaaa111 red 1),$(snap bbbb222 pending 1),$(snap bbbb222 pending 1)]"
  echo "$output" | jq -e '.result.counters.resolve == 2 and .result.counters.wait == 1'
}

@test "pr-until-green: a gated check first red after the last push still gets its resolve pass" {
  local red gate
  red="$(snap aaaa111 red 1)"
  gate="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved"]')"
  jq --argjson s "[$red,$red,$red,$red,$red,$gate]" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = [{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},
        {status: "ALL-GREEN", thread_gated: [{name: "threads resolved", evidence: "unresolved conversations"}]}]' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/late.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/late.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.fix == 5 and ([.calls[] | select(.label == "ci-fixer gated-check")] | length == 1 and (.[0].prompt | contains("Change no file")))'
}

@test "pr-until-green: the gated-check dispatch only reports, and unfixed work escalates" {
  local red gate
  red="$(snap aaaa111 red 1)"
  gate="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved"]')"
  jq --argjson s "[$red,$red,$red,$red,$red,$gate]" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = [{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},{status: "FIXES-READY"},
        {status: "FIXES-READY", thread_gated: [{name: "threads resolved", evidence: "unresolved conversations"}]}]' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/late.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/late.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "ESCALATED" and ([.calls[] | select(.label == "ci-fixer gated-check")] | length == 1 and (.[0].prompt | contains("fix the ROOT CAUSE") | not))'
}

# A red check that waits for the threads, once every fix round is used up.
pug_late_gate() { # $1 = snapshots after the gate one, $2 = gated-check reply
  local red gate
  red="$(snap aaaa111 red 1)"
  gate="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved"]')"
  jq --argjson s "[$red,$red,$red,$red,$red,$gate$1]" --argjson last "$2" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = ([range(5) | {status: "FIXES-READY"}] + [$last])' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/late.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/late.json"
  [ "$status" -eq 0 ]
}
GATED_OK='{"status":"ALL-GREEN","thread_gated":[{"name":"threads resolved","evidence":"unresolved conversations"}]}'

@test "pr-until-green: six resolve passes per head, then the resolve counter is named" {
  local s
  s="$(snap aaaa111 red 1)"
  for _ in 1 2 3 4 5 6 7 8 9; do s="$s,$(snap bbbb222 pending 1)"; done
  pug_snapshots "[$s]"
  echo "$output" | jq -e '.result.result == "ESCALATED" and ([.calls[] | select(.label | startswith("pr-comment-resolver resolve"))] | length == 6)
    and (.result.escalation | contains("resolve budget exhausted") and contains("resolve 7/6"))'
}

@test "pr-until-green: a new head starts the resolve count again" {
  local s
  s="$(snap aaaa111 red 1)"
  for _ in 1 2 3 4; do s="$s,$(snap bbbb222 pending 1)"; done
  for _ in 1 2 3 4; do s="$s,$(snap cccc333 pending 1)"; done
  pug_snapshots "[$s]"
  echo "$output" | jq -e '.result.result == "SUCCESS" and ([.calls[] | select(.label | startswith("pr-comment-resolver resolve"))] | length == 8)'
}

@test "pr-until-green: a sensor payload without ci.missing is refused" {
  pug_snapshots "[$(snap aaaa111 red 1 | jq -c 'del(.ci.missing)')]"
  echo "$output" | jq -e '.result.result == "ESCALATED" and (.result.escalation | contains("missing ci.missing")) and .result.ci.missing == []'
}

@test "pr-until-green: the sensor is asked for ci.missing, in the schema and the fallback" {
  pug_snapshots "[$(snap aaaa111 red 1)]"
  echo "$output" | jq -e '[.calls[] | select(.label == "pr-state")][0]
    | (.schema.properties.ci.required | index("missing")) != null and (.prompt | contains("\"missing\":[]"))'
}

@test "pr-until-green: waiting on a gated check counts as resolve, not as a reviewer wait" {
  local red gate
  red="$(snap aaaa111 red 1)"
  gate="$(snap bbbb222 red 0 | jq -c '.ci.failing = ["threads resolved"]')"
  jq --argjson s "[$(jq -c '.ci.failing = ["threads resolved", "unit testing"]' <<<"$red"),$gate]" "$PUG_ONE_PUSH"' | .replies[0].reply |= ($s + .[1:])
    | (.replies[] | select(.match == "^ci-fixer") | .reply) = '"$GATED_OK"'' \
    "$FX/pug-full-loop.json" >"$BATS_TEST_TMPDIR/idle.json"
  run node "$HARNESS" "$WF/fe-sdlc-pr-until-green.js" "$BATS_TEST_TMPDIR/idle.json"
  [ "$status" -eq 0 ]
  echo "$output" | jq -e '.result.result == "SUCCESS" and .result.counters.resolve == 1 and .result.counters.wait == 1'
}

@test "pr-until-green: the gated-check question is asked once per head" {
  local after lint
  lint="$(snap bbbb222 red 1 | jq -c '.ci.failing = ["threads resolved", "lint"]')"
  after="$(snap bbbb222 pending 1 | jq -c '.verdict = "WAIT"')"
  pug_late_gate ",$after,$lint" "$GATED_OK"
  echo "$output" | jq -e '.result.result == "ESCALATED" and ([.calls[] | select(.label == "ci-fixer gated-check")] | length == 1)'
}

@test "pr-until-green: a red check named without its message is not thread-gated" {
  pug_late_gate "" '{"status":"ALL-GREEN","thread_gated":[{"name":"threads resolved","evidence":" "}]}'
  echo "$output" | jq -e '.result.result == "ESCALATED" and .result.thread_gated == []'
}
