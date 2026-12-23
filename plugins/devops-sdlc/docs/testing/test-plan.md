# DevOps verification plan

Run from the marketplace repository root with the selected CLI already authenticated.
Keep reports outside the plugin input tree and use an immutable reviewed snapshot for live assessment; do not change it while a campaign runs.
`uv` supplies PyYAML for the shared artifact loader; the operational helpers stay standard-library Python. The layers and their limits are in [the test strategy](test-strategy.md).

## Deterministic gates

```bash
uvx --with pyyaml==6.0.3 coverage@7.6.7 run --rcfile=/dev/null --branch \
  --source=plugins/devops-sdlc/scripts -m unittest discover -s plugins/devops-sdlc/tests
uvx coverage@7.6.7 report --rcfile=/dev/null --fail-under=100
uvx ruff@0.15.6 check plugins/devops-sdlc
uvx ruff@0.15.6 format --check plugins/devops-sdlc
uvx ty@0.0.21 check plugins/devops-sdlc/scripts
python3 tools/ci/bandit_scan.py plugins/devops-sdlc/scripts \
  plugins/devops-sdlc/tests/ledger_reference \
  plugins/devops-sdlc/tests/fixtures_runner.py
uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts
uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py plugins/devops-sdlc
npx --yes markdownlint-cli2@0.24.0 'plugins/devops-sdlc/**/*.md'
claude plugin validate plugins/devops-sdlc --strict
```

Require 100% statement and branch coverage of `plugins/devops-sdlc/scripts` without exclusions, ruff with complexity at most 10 per function, and zero lint findings.
`--rcfile=/dev/null` keeps the repository configuration from excluding entry-point lines. Record the actual test, statement and branch totals of the evaluated source in the campaign report.

## Fixtures and replay

`TRUSTED_PYTHON` is the absolute path of the trusted interpreter, set once as in the release gate below; a bare `python3` is never used for a helper or a test run.

```bash
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/fixtures_runner.py static
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/scenario_replay.py
```

The first command needs the pinned tools of the workflow `devops-k8s-fixtures.yml` on the path; a missing tool stops the command with an error, and the job fails; it is never a pass.
The same workflow runs the k3d smoke job on every pull request and the runtime proofs on a manual dispatch only. The replay exits 0 and prints the number of scenarios and controls.

## Complete prompt-quality gate

```bash
uv run --with pyyaml==6.0.3 python plugins/devops-sdlc/tests/prompt_judge.py \
  --plugin-root plugins/devops-sdlc --backend codex --model MODEL \
  --jobs 3 --timeout 300 > prompt-judge-report.json
```

`MODEL` is the model the maintainer selects for the backend. The command invokes every artifact with three votes each and every calibration case.
Omit `--dimensions` for the full gate: a subset reports PARTIAL and exits nonzero.
Require PASSED, complete inventory and dimension coverage, valid exact citations, unchanged input hashes and a calibrated backend, version and model identity.

## Complete behavioral gate

```bash
uv run --with pyyaml==6.0.3 python plugins/devops-sdlc/tests/behavior_judge.py \
  --plugin-dir plugins/devops-sdlc --backend codex \
  --model MODEL --judge-model MODEL \
  --calibrate --require --jobs 2 --timeout 300 --report behavior-report.json
```

Require every catalog scenario plus the calibration seeds. Omit `--ids` for the full gate: a selected-case smoke run cannot establish catalog completion. Keep runner and judge provenance and verify `full_catalog` and the unchanged catalog and plugin inputs. Replay the catalog offline first.

## Campaign exit and open evidence

Preserve failed diagnostics beside the final complete campaigns.
Record the actual current pull request head, the CI results and the paginated review dispositions before delivery; an older green head or a skipped LLM job cannot substitute for current source verification.
A blocked BMALPH child run remains BLOCKED even when the parent handoff validates.

## Release gate

The gate below was first run for 0.2.0 and is run again for every release, 0.3.0 included.

The gate runs once on the head of the release pull request, after the deterministic gates, the fixtures and replay, and both judge gates above have passed on that same head. Each line below is a pass or fail check, and a check that cannot run is `not run`, never a pass.

```bash
export TRUSTED_PYTHON="$(realpath "$(command -v python3)")"
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/component_state.py check --epic 7
RELEASE_POINT=1 RELEASE_EPIC=7 "$TRUSTED_PYTHON" -I -m unittest discover \
  -s plugins/devops-sdlc/tests -p test_release_points.py
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/scenario_replay.py
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/automation_coverage.py \
  plugins/devops-sdlc/docs/automation-inventory.json --baseline REVIEWED_BASELINE.json
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/scripts/result_record.py validate \
  --profile .claude/devops-sdlc.yml --base BASE_SHA --head HEAD_SHA \
  target/do-sdlc/result/N-SLUG.json
```

`BASE_SHA` and `HEAD_SHA` are the base and head of the release pull request, and `N-SLUG` names the run record of its release issue. The record must be accepted, and the commit status `BMAD FR/NFR Review Gate` of `HEAD_SHA` must be `success`.

The release pull request also passes the shared review gate, the last check before it is marked ready: `/do-sdlc-review-gate` runs the six reviewers on `HEAD_SHA`, the check below exits 0 on that same head, and the rendered table is in the pull request body. A new push after the check changes the head and needs a new run.

```bash
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/skills/review-gate/scripts/review_gate_check.py check \
  --record "$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"
```

| Check | Required result |
| --- | --- |
| Deterministic gates | every command exits 0, 0 lint findings, 100% statement and branch coverage of `scripts/` |
| Fixtures workflow and replay | exit 0, zero failing scenarios and zero mis-judged controls, the recorder shows 0 mutating calls to a non-local context and 0 forbidden calls |
| Component counts | 9 commands, 16 agents, 32 skills, 2 guides, 36 script modules plus the retained `devops.py` helper, exactly 78 test modules, 5 contract files and `THIRD_PARTY_NOTICES.md` |
| `check --epic 7` | prints `CORPUS` of at most 816,000 bytes and `SNAPSHOT` within `MAX_SNAPSHOT_BYTES = 6_500_000` bytes and `MAX_FILES = 810`, with no symlink |
| Release point test | `test_release_points.py` passes with `RELEASE_POINT=1` and `RELEASE_EPIC=7` |
| Automation rate | `automation_coverage.py` reports the rate as observed over the applicable rows; the 90 percent target is an open owner item and is never a pass condition here |
| Release run record | `result_record.py validate` accepts the record of the release issue |
| Review gate status | `BMAD FR/NFR Review Gate` is `success` on the head |
| Live `behavior_judge` run | over the 60 scenarios and 13 controls: 0 failing scenarios, 0 mis-judged controls, and the report attached to the release pull request; `not run` here |
| K12 | open and not met: the re-scope comment is posted on #307 and the one on #26 waits for its owner's acknowledgment; the #307 comment alone never counts as K12 met |
| Retired JSON profile | the 0.1.0 profile name appears only in `docs/migration-from-0.1.md`, the migration step of `commands/do-sdlc-setup.md`, `tests/fixtures/` and the test that guards it; `scripts/devops.py` takes the profile path as a required argument and names no default |

Before tagging, `python3 tools/plugin-evals/check_record.py --release devops-sdlc` passes on the commit to be tagged.
On tag builds the `eval-record` job also requires a full, current trigger pass. devops-sdlc has trigger cases, so this check fails until a full, current trigger pass of all of them is recorded.

### Recorded run

The checks that the plugin tree alone decides were run on the tree of Story 7.5:

| Check | Observed |
| --- | --- |
| `check --epic 7` | `OK epic 7: 51 required components present`; `CORPUS: 621845 bytes over 51 components, ceiling 816000`; `SNAPSHOT: 4762537 bytes in 679 files, limits 6500000 and 810` on a clean checkout of commit ca1e6d8 (a working tree with untracked files reads more; the figure moves with every later commit, so it is read again at release) |
| Release point test | 33 tests, OK |
| Scenario replay | 60 scenarios, 13 calibration controls, 171 recorded calls, 0 mutating non-local, 0 forbidden |
| Repository lint, plugin validation | 0 findings; `claude plugin validate --strict` passed |
| Automation rate | 0 of 40 applicable rows, 0 percent, `reported_automation_target_met` null (no baseline given, so no verdict), inventory `k8s-baseline-1`; the 90 percent target stays open and not met; a run with `--baseline` records a true or false value |
| Counts | 8 commands, 10 agents, 31 skills, 2 guides, 36 script modules plus the retained `devops.py` helper, 78 test modules, 5 contract files |

The test module count is the exact pin of 78, re-pinned from Story 6.8 after the Epic 8 proofs and the per-skill test modules, and `test_the_test_module_count_equals_the_pinned_count` asserts it.
The static fixtures run needs the pinned tools of the workflow on the path and prints `not run (tool missing)` with exit code 2 when one is absent; the live judge gates need an authenticated backend and are `not run` without one.
A run that is `not run` is never a pass and the release is not cut.
The release run record and the commit status exist only for a real release pull request, so they are checked at that pull request and not here.

### Automation target

The 90 percent automation rate is measured by the reporter against a reviewed baseline, and it is an owner item that depends on real cluster operations ([the strategy](test-strategy.md), [the inventory](../automation-inventory.md)). The gate records it as open and not met until the rehearsal node and the HA cluster run those operations; operational cluster outcomes stay outside achieved results.
