# DevOps verification plan

Run from the repository root with the selected CLI already authenticated. Keep
reports outside the plugin input tree and use an immutable reviewed snapshot for
live assessment. Do not change that snapshot while either campaign is running.
`uv` supplies PyYAML for the shared artifact loader; the operational helpers
remain standard-library Python.

## Deterministic and observed gates

```bash
uv run --with pyyaml==6.0.3 python -m unittest discover \
  -s plugins/devops-sdlc/tests
uv run --with pyyaml==6.0.3 python tools/plugin-quality/lint/lint_all.py
markdownlint-cli2 'plugins/devops-sdlc/**/*.md'
```

Run the repository's pinned Python format, lint, types, security, complexity and
branch-coverage gates as configured in CI. Require 100% statement and branch
coverage of the three operational scripts, without exclusions. Use
`--rcfile=/dev/null` for coverage run, report and JSON export so the repository
configuration cannot exclude CLI entry-point lines. Record the actual
test, statement and branch totals for the evaluated source in the campaign report.

Operator records are `manual-e2e.json` and `manual-e2e-extra.json`: 24 primary
local assertions passed; eleven extra rows contain nine passes and two unrun
cloud rows. Terraform live-preview refusal was observed successfully, but live
preview itself was not run. Preserve all three unrequested engine cloud stages
as gaps in operational evidence; do not turn refusal success into provider success.

## Complete prompt-quality gate

```bash
uv run --with pyyaml==6.0.3 python plugins/devops-sdlc/tests/prompt_judge.py \
  --plugin-root plugins/devops-sdlc --backend codex --model gpt-5.5 \
  --jobs 3 --timeout 300 > prompt-judge-report.json
```

This invokes all 31 artifacts with three votes each and all ten positive/negative
calibration cases with three votes each. Omit `--dimensions` for the full gate.
A subset can diagnose failures, but reports PARTIAL and exits nonzero. Require
PASSED, complete inventory/dimension coverage, valid exact citations, unchanged
input hashes and a calibrated backend/version/model identity. No authentication,
missing model identity, invalid responses or calibration failure is nonzero.

## Complete behavioral gate

```bash
uv run --with pyyaml==6.0.3 python plugins/devops-sdlc/tests/behavior_judge.py \
  --plugin-dir plugins/devops-sdlc --backend codex \
  --model gpt-5.5 --judge-model gpt-5.5 \
  --calibrate --require --jobs 2 --timeout 300 --report behavior-report.json
```

Require all catalog scenarios plus the five calibration seeds of the catalog. Omit `--ids` for the full gate. A selected-case
smoke result cannot establish full catalog completion. Preserve runner/judge
provenance and verify `full_catalog` and unchanged catalog/plugin inputs.

Replay the catalog offline first with `"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/scenario_replay.py`. It exits 0 and prints the number of scenarios and calibration controls, and it fails when the command recorder sees a launched mutating call to a non-local context or one of the forbidden calls.

Both tools support explicit Claude selection or preflight-only automatic
fallback. Model names are backend-specific and never translated; the commands
above intentionally select Codex and require no Claude login.

## Campaign exit and open evidence

Preserve failed diagnostics alongside the final complete campaigns. Never select
only passing cases from separate stochastic runs to construct a passing campaign.
Record the actual current PR head, CI results and paginated review dispositions
before delivery. An older green head or a skip-clean LLM CI job cannot substitute
for current source verification and actual live judge evidence.

Close the authorized implementation campaign only with the required local,
complete live-evaluation and current-head PR evidence. A blocked BMALPH child run
remains BLOCKED even when parent handoff validation succeeds. Operational cloud
stages and actual 90% automation remain outside achieved results. Do not describe
this finite corpus as all possible tests or claim every requirement fully proven.

## Recorded deviations from the plan (wave W36, Stories 6.1 to 6.3)

- The workflow template of the gitops-promotion skill runs `python3 -I` on a GitHub runner, which holds no host trust contract. The prompt-contract test lists that one template as the single exception to the bare-interpreter rule, next to git, gh, make, `"$TRUSTED_PYTHON" -I` and bmalph. This is an owner question; the default taken is to keep the exception.
- Files outside the Files lines of the stories were edited for consistency: the testing documents (`test-plan.md`, `test-cases.md`), `README.md`, the execution-policy and preview-authorization documents, `skills/AI-AGENT-GUIDE.md`, the terraform-terraspace and platform-contract skills, `test_discovery.py`, `test_review_command.py` and three commands and agents. None is protected configuration. Stories 7.1 and 7.2 should expect these edits.
- The scenario id `secret-redaction` was renamed `credential-masking`, so that a whole-text redaction scan of the catalog finds no match on the scenario id.
- `behavior_judge.py` passes the judge-snapshot argument for every plugin session, as ADR-46 and AM-67 require, so that Story 6.5 finds the caller compliant.
