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
uvx 'bandit[toml]@1.8.6' -c pyproject.toml -r plugins/devops-sdlc/scripts
uvx xenon@0.9.3 --max-absolute B --max-modules B --max-average A plugins/devops-sdlc/scripts
uv run --with pyyaml==6.0.3 --no-project python tools/plugin-quality/lint/lint_all.py
npx --yes markdownlint-cli2 'plugins/devops-sdlc/**/*.md'
claude plugin validate plugins/devops-sdlc --strict
```

Require 100% statement and branch coverage of `plugins/devops-sdlc/scripts` without exclusions, ruff with complexity at most 10 per function, and zero lint findings.
`--rcfile=/dev/null` keeps the repository configuration from excluding entry-point lines. Record the actual test, statement and branch totals of the evaluated source in the campaign report.

## Fixtures and replay

```bash
python3 -I plugins/devops-sdlc/tests/fixtures_runner.py static
"$TRUSTED_PYTHON" -I plugins/devops-sdlc/tests/scenario_replay.py
```

The first command needs the pinned tools of the workflow `devops-k8s-fixtures.yml` on the path; a missing tool is `not run (tool missing)`, never a pass.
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

The release gate of 0.2.0 also needs the commit status `BMAD FR/NFR Review Gate` on the head and a valid release result record. Operational cluster outcomes and the 90% automation target stay outside achieved results, as [the strategy](test-strategy.md) states.
