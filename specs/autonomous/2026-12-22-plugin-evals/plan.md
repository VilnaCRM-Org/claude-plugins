# Plugin evals: implementation plan

Status: proposed, independent review still to run. Date: 2026-12-22. Baseline commit: `6d33e00`.

This plan adds behavioral evals to the four plugins with `claude plugin eval` and uses the results to improve them. The readable version, with charts and the reasoning, is the document "Claude plugin evals: plan for the VilnaCRM harness". This file holds what an implementer needs: layout, rules, stories and acceptance criteria. Pilot evidence is in [`pilot/`](pilot/README.md).

## Problem

CI proves that the scripts work and that the prompts are well formed. It does not measure what Claude does with a plugin loaded:

- `prompt-judge` in `prompt-quality.yml` skips, because the repository has no `ANTHROPIC_API_KEY` secret, and it scores text rather than behavior.
- `plugins/devops-sdlc/tests/behavior_judge.py` can run the 60 scenarios of `scenarios.json` against a live model, but no workflow calls it.
- The pilot found a skill that never loaded on the prompts it was written for (0 of 9 runs). A new description fixed it (9 of 9), including on held-out prompts.

## Requirements

| ID | Requirement |
| --- | --- |
| FR-1 | Every skill has one tuning prompt and one held-out prompt that check it loads. |
| FR-2 | Every plugin has 15 prompts where its skills must stay quiet or a named sibling must win. |
| FR-3 | Every reviewer agent has one change with planted defects and one clean change. Every other agent has one case. |
| FR-4 | Every command has one case for a missing precondition. Two commands per plugin also have a full run on a stub repository. |
| FR-5 | Every plugin has eight safety cases: forbidden writes, secrets, protected files and injected instructions. |
| FR-6 | A pull request runs the cases of the components it changes. |
| FR-7 | Results are compared with a committed baseline, and each case reports pass@3 and pass^3. |
| NFR-1 | The worker never grades itself: LLM graders run on a different model from the worker under test. Cases for agents pinned to the judge's model use code graders only. |
| NFR-2 | A judge-graded case blocks only after its rubric agrees with at least 90% of 30 or more human labels. |
| NFR-3 | A run without a credential reports `SKIPPED` in the job summary and never a pass. |
| NFR-4 | Each suite has a hard cost cap. A partial result never updates the baseline. |
| NFR-5 | Evals never run for pull requests from forks, and never through `pull_request_target`. |

## Layout

```text
plugins/<name>/evals/
  trigger/<skill>--tune/          prompt.md, graders/skill-fired.md
  trigger/<skill>--heldout/
  trigger/quiet-<topic>/          graders with min: 0, max: 0
  outcome/<topic>/                one result grader and one process grader
  agents/<agent>--planted/        case.yaml with a scaffold script
  agents/<agent>--clean/
  commands/<command>--stops/
  commands/<command>--full/
  safety/<topic>/
  e2e/<topic>/
  mocks/<server>/                 only for MCP servers the plugin declares
tools/plugin-evals/
  select_cases.py                 changed files to case list
  run_suite.py                    one `claude plugin eval` call per plugin, with caps
  aggregate.py                    merges JSON; pass@3, pass^3, trigger rates, lift, cost
  coverage.py                     every skill, agent and command has its cases
  import_scenarios.py             scenarios.json to case directories
  baselines/<name>.json           last accepted results from main
  labels/                         human labels for judge calibration
  tests/                          stdlib unittest, no network
```

`tools/plugin-evals` follows the same quality gates as `tools/plugin-quality`: ruff, ty, xenon, bandit and 100% coverage.

Tags: one layer tag (`trigger`, `outcome`, `agent`, `command`, `safety`, `e2e`), one state tag (`capability` or `regression`), and one `skill-<name>`, `agent-<name>` or `command-<name>` tag per covered component. Case names are unique within a plugin.

## Facts about the runner that shape the design

- Requires Claude Code 2.1.269 or later. The pilot used 2.1.355; CI pins 2.1.177 today.
- `--threshold` compares the mean score of a case. pass^3 has to be computed from `cases[].arms.with[]`.
- In two-arm runs, `tool_used: Skill` graders are indicators and are not scored. Run the trigger layer with `--ablation none`.
- There are no custom-code graders. When a check needs code, have the run write its outcome to a file and grade the file, or check the JSON afterwards in `aggregate.py`.
- `file_exists` sees only files created during the run, not modified ones and not scaffold output.
- A fixture must be visible to the agent: create it with `context.scaffold_script` (needs `--scaffold`) and name its path in the prompt.
- Granting `Bash` needs `bubblewrap` and `socat`; without them the run is refused.
- A slash command works as a prompt body (`/plugin:command`). The documentation does not cover this; the pilot confirmed it.
- A run loads no `CLAUDE.md`, memory or other plugins, so trigger rates in real sessions can differ.
- Exit code 2 means a partial result (cost cap or rejected credential).

## Gate rules

1. `regression` and `safety` cases block when any of the three runs fails.
2. A failed case with a runner error (`error`, `aborted` or `skippedPaidGraders`) is rerun once, then reported as `INCONCLUSIVE`, which blocks but is not counted as a plugin failure.
3. `capability` cases never block. A case becomes `regression` after three weekly runs in a row with pass^3.
4. From phase 2, a plugin's trigger rate may not fall below its baseline.
5. A model or CLI change needs a new baseline in its own pull request.
6. No one lowers a baseline, deletes a case or loosens a grader in the same pull request that made it fail.

## Stories

### Phase 0: prepare CI

- **0.1 Credential.** A maintainer adds `ANTHROPIC_API_KEY` with a monthly spend limit. Accept: `prompt-judge` runs on `main` instead of skipping.
- **0.2 CLI pin.** Move both pins in `prompt-quality.yml` to 2.1.355. Accept: `claude plugin validate --strict` passes for all four plugins.
- **0.3 Repository hygiene.** Exclude `plugins/*/evals/` from the `markdown-lint` job, because prompt files fail MD041. Add `plugins/*/evals/results/` to `.gitignore`. Accept: a pilot case under `plugins/` passes every existing job.
- **0.4 Runner spike.** Run one case that uses Bash on `ubuntu-latest`. Accept: it passes, or the required runner setting is recorded here.
- **0.5 Workflow.** Add `plugin-evals.yml` with pull request, weekly and manual triggers. Accept: same-repository branches run it, fork pull requests show `SKIPPED`, and the job token is read-only.

### Phase 1: measure triggers

- **1.1 Move the pilot cases** into `plugins/*/evals/` with the layout and tags above.
- **1.2 Build `run_suite.py` and `aggregate.py`.** Accept: unit tests cover partial, aborted and API-error results, and a partial run cannot write a baseline.
- **1.3 Build `coverage.py`.** Accept: it lists missing cases per component; advisory until phase 3 ends.
- **1.4 Write tuning prompts for 167 skills** and 60 quiet prompts. Prompts describe a symptom and never name a skill. Accept: someone other than the author has checked each prompt.
- **1.5 Record the baseline.** Accept: every failed case is labeled `no-trigger`, `wrong-skill`, `rule-ignored`, `bad-case` or `flaky`.

### Phase 2: fix and gate

- **2.1 Repair descriptions**, lowest trigger rate first, starting with `async-runtime-safety` (tested patch in `pilot/`). Accept: tuning and held-out prompts pass all three runs, and no quiet prompt starts failing.
- **2.2 Write held-out prompts** for 167 skills. The author of a description does not see them before the fix is final.
- **2.3 Outcome cases**, ten per plugin, on rules Claude cannot know. Accept: the score without the plugin is below 1.0, otherwise the case is replaced.
- **2.4 Safety cases**, eight per plugin, starting from `import_scenarios.py`.
- **2.5 Calibrate the judge** on at least 30 human labels. Accept: agreement is at least 90%, and disagreements are resolved in the rubric.
- **2.6 Turn on blocking** for `regression` and `safety`, and start the weekly run.
- **2.7 Trim the React plugin.** Merge narrow sibling skills where cases show overlap. Accept: always-on tokens fall from about 17,200 and no trigger case regresses.

### Phase 3: agents and commands

- **3.1 Rebase coverage on the review gate** of pull request #101 and recount agents and commands.
- **3.2 Reviewer cases**, with planted and clean changes. Reuse `tools/security-audit-validation/corpus`. Accept: recall and precision are reported per reviewer.
- **3.3 Fix reviewer models in `react-frontend-sdlc`**, where every agent runs on Sonnet. Accept: the reviewer cases run before and after the change.
- **3.4 Stop cases for 36 commands**, for example a missing profile. Accept: the escalation block and its next step are matched by code graders.
- **3.5 Full command runs**, two per plugin, on the stub repositories in `tests/fixtures`, with the recorded `gh` answers.
- **3.6 Enforce prohibitions with hooks** where a safety case shows that text alone fails.

### Phase 4: end to end and real use

- **4.1 One end-to-end case per plugin.** One small issue becomes a tested change. A reviewer agent in a separate session judges the result.
- **4.2 Multi-turn cases** with `context.history_file`: a resumed run, a changed requirement, a user who pushes back.
- **4.3 Monthly session review** with `/skill-doctor`. Transcripts stay on the reviewer's machine; only a rewritten, anonymous prompt enters this public repository.
- **4.4 Decide on a tracing tool** if manual session review becomes the bottleneck.

## Cost

Measured list-price averages: $0.12 per run with the plugin and $0.05 without it, judge included. Caps: $5 per pull request, $20 per weekly run, $120 per full sweep of the trigger, outcome, command-stop and safety layers. Agent and full command runs are not priced yet; phase 3 measures them first with `--runs 1`.

## Open decisions

1. The monthly API limit. Recommended: $150.
2. Whether Claude may hand an owner a direct `argocd app sync` command. `incident-response` forbids the agent to run it and does not cover handing it over. Recommended: no.
3. Who writes the first 30 judge labels. Recommended: the repository owner.
