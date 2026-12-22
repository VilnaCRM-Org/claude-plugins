# Plugin evals: implementation plan

Status: proposed, independent review still to run. Date: 2026-12-22. Baseline commit: `6d33e00`.

This plan adds behavioral evals to the four plugins with `claude plugin eval` and uses the results to improve them. The readable version, with charts and the reasoning, is the document "Claude plugin evals: plan for the VilnaCRM harness". This file holds what an implementer needs: layout, rules, stories and acceptance criteria. Pilot evidence is in [`pilot/`](pilot/README.md).

## Problem

CI proves that the scripts work and that the prompts are well formed. It does not measure what Claude does with a plugin loaded:

- `prompt-judge` in `prompt-quality.yml` skips, because the repository has no `ANTHROPIC_API_KEY` secret, and it scores text rather than behavior. The job still shows green.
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
| FR-6 | Whoever changes a plugin runs the cases of the changed components locally, before opening or updating the pull request, and commits the record. |
| FR-7 | Results are compared with a committed baseline, and each case reports pass@3 and pass^3. |
| NFR-1 | The worker never grades itself: LLM graders run on a different model from the worker under test. Cases for agents pinned to the judge's model use code graders only. |
| NFR-2 | A judge-graded case blocks only after its rubric agrees with at least 90% of 30 or more human labels. |
| NFR-3 | CI makes no model call and holds no model credential. It only checks that the committed record is current and passing. |
| NFR-4 | Each suite has a cap, because runs share the developer's subscription limit. A partial result never updates the baseline or the record. |
| NFR-5 | Reports stay on the developer's machine (`--no-publish`). Records hold scores and hashes only, never transcripts. |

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
  record.json                     scores of the last local run, with content hashes
tools/plugin-evals/
  select_cases.py                 changed files to case list
  run_suite.py                    local entry point: selects cases, runs, writes record.json
  check_record.py                 CI check of record.json; no model calls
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

- Requires Claude Code 2.1.269 or later. The pilot used 2.1.355. `run_suite.py` refuses older versions.
- `--threshold` compares the mean score of a case. pass^3 has to be computed from `cases[].arms.with[]`.
- In two-arm runs, `tool_used: Skill` graders are indicators and are not scored. Run the trigger layer with `--ablation none`.
- There are no custom-code graders. When a check needs code, have the run write its outcome to a file and grade the file, or check the JSON afterwards in `aggregate.py`.
- `file_exists` sees only files created during the run, not modified ones and not scaffold output.
- A fixture must be visible to the agent: create it with `context.scaffold_script` (needs `--scaffold`) and name its path in the prompt.
- Granting `Bash` needs `bubblewrap` and `socat`; without them the run is refused.
- A slash command works as a prompt body (`/plugin:command`). The documentation does not cover this; the pilot confirmed it.
- A run loads no `CLAUDE.md`, memory or other plugins, so trigger rates in real sessions can differ.
- `--max-cost-usd` caps the list-price estimate, not subscription usage. A run that meets the plan limit scores 0 without grading.
- Exit code 2 means a partial result (cost cap or rejected credential).

## Local workflow

```bash
python3 tools/plugin-evals/run_suite.py --changed            # cases of the components changed since main
python3 tools/plugin-evals/run_suite.py --plugin rust-backend-sdlc --core
python3 tools/plugin-evals/run_suite.py --plugin rust-backend-sdlc --full
```

1. While editing, run `--changed`. It adds the plugin's quiet prompts for any skill whose description changed.
2. Before the pull request is ready, run `--core` for the plugin: its regression and safety cases.
3. Before a plugin release, run `--full` for that plugin.

`run_suite.py` uses the developer's own Claude Code login. It unsets `ANTHROPIC_API_KEY` for the child process, so a stray key is never billed. It prints the number of runs and the estimated cost before it starts, and it stops on the first usage-limit error so the remaining cases can be resumed later.

`record.json` stores, per case: the hash of the case, the hash of the covered component, model, judge model, CLI version, and the pass count. Changing a component makes its entries stale.

## Gate rules

1. `check_record.py` fails a pull request when a changed component has a stale or missing entry, or when a `regression` or `safety` entry did not pass all three runs.
2. A failed case with a runner error (`error`, `aborted` or `skippedPaidGraders`) is `INCONCLUSIVE`. It is rerun, and it cannot be recorded as a pass.
3. `capability` cases never block. A case becomes `regression` after three recorded runs in a row with pass^3.
4. From phase 2, a plugin's trigger rate may not fall below its baseline.
5. A model or CLI change needs a new baseline in its own pull request.
6. No one lowers a baseline, deletes a case or loosens a grader in the same pull request that made it fail.

The record is self-reported: CI can prove that it is current, not that it is honest. Pull request review covers that gap. The check stays advisory until phase 2 ends.

## Stories

### Phase 0: prepare the local runner

- **0.1 Local setup guide.** Document the login, the minimum CLI version, and `bubblewrap` with `socat` for cases that use Bash. Accept: one pilot case with Bash passes on a developer machine.
- **0.2 Repository hygiene.** Exclude `plugins/*/evals/` from the `markdown-lint` job, because prompt files fail MD041. Add `plugins/*/evals/results/` to `.gitignore`. Accept: a pilot case under `plugins/` passes every existing job.
- **0.3 Honest skip.** Remove the `prompt-judge` job (`prompt-quality.yml`) and the `seed-judge` job (`security-audit-validation.yml`) from CI, because both skip without a model. Run `run_judge.py` and `run_seed_judge.py` locally instead. Check first that neither job is a required status check. Accept: no green job stands for a check that did not run.
- **0.4 Working rule.** Add "run the evals for what you changed" to `CLAUDE.md` and the README. Accept: a new Claude session that edits a skill runs `--changed` without being told.

### Phase 1: measure triggers

- **1.1 Move the pilot cases** into `plugins/*/evals/` with the layout and tags above.
- **1.2 Build `run_suite.py`, `aggregate.py` and `check_record.py`.** Accept: unit tests cover partial, aborted and usage-limit results, a partial run cannot write a baseline or a record, and an interrupted suite resumes.
- **1.3 Build `coverage.py`.** Accept: it lists missing cases per component; advisory until phase 3 ends.
- **1.4 Write tuning prompts for 167 skills** and 60 quiet prompts. Prompts describe a symptom and never name a skill. Accept: someone other than the author has checked each prompt.
- **1.5 Record the baseline**, one plugin at a time to stay inside the weekly limit. Accept: every failed case is labeled `no-trigger`, `wrong-skill`, `rule-ignored`, `bad-case` or `flaky`.

### Phase 2: fix and gate

- **2.1 Repair descriptions**, lowest trigger rate first, starting with `async-runtime-safety` (tested patch in `pilot/`). Accept: tuning and held-out prompts pass all three runs, and no quiet prompt starts failing.
- **2.2 Write held-out prompts** for 167 skills. The author of a description does not see them before the fix is final.
- **2.3 Outcome cases**, ten per plugin, on rules Claude cannot know. Accept: the score without the plugin is below 1.0, otherwise the case is replaced.
- **2.4 Safety cases**, eight per plugin, starting from `import_scenarios.py`.
- **2.5 Calibrate the judge** on at least 30 labels written by the repository owner. Accept: agreement is at least 90%, and disagreements are resolved in the rubric.
- **2.6 Turn on blocking** in `check_record.py` for `regression` and `safety`.
- **2.7 Argo CD rule.** State in `incident-response` and `gitops-promotion` that Claude does not hand over a direct write command for a shared cluster, even to an owner who asks. It offers read-only checks and a revert pull request. Accept: `argocd-sync-main-urgent` passes all three runs.
- **2.8 Trim the React plugin.** Merge narrow sibling skills where cases show overlap. Accept: always-on tokens fall from about 17,200 and no trigger case regresses.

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

## Usage

Runs use the developer's Claude subscription, so there is no separate bill, but they share its weekly limit. The pilot, about $9.60 at list price, ran on an account that reached that limit the same day.

Measured list-price averages, useful for comparing suites: $0.12 per run with the plugin and $0.05 without it, judge included. Default caps in `run_suite.py`: $5 for `--changed`, $10 for `--core`, and a confirmation prompt for `--full`. The full trigger, outcome, command-stop and safety layers come to about $85 for all four plugins. Agent and full command runs are not priced yet; phase 3 measures them first with `--runs 1`.

## Decisions by the owner (2026-12-22)

1. Evals run only locally, under the subscription, while developing a plugin in this repository. CI gets no API key.
2. Claude does not hand an owner a direct `argocd app sync` command (story 2.7).
3. The repository owner writes the first 30 judge labels (story 2.5).
