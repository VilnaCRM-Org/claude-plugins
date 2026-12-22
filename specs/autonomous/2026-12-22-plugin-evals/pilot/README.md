# Pilot cases and results (2026-12-22)

Eleven `claude plugin eval` cases, run on scratch copies of the plugins at commit `6d33e00` with Claude Code 2.1.355, with a mid-tier worker model and a stronger judge model. Total list-price cost of every pilot run: about $9.60.

They live here, outside `plugins/`, so that nothing ships or runs in CI before story 0.2 lands. To run them, copy one plugin's directory to `plugins/<name>/evals/` in a scratch checkout:

```bash
claude plugin eval plugins/rust-backend-sdlc --trust-plugin --scaffold --runs 3 -j 8 \
  --model "$WORKER_MODEL" --judge-model "$JUDGE_MODEL" \
  --no-publish --max-cost-usd 5 --threshold 0 --json /tmp/rust.json
```

`--scaffold` is needed by `security-lens-idor` only.

## Results, three runs per arm

| Case | Score with | Score without | Expected skill or agent called |
| --- | --- | --- | --- |
| rust / async-handler-stalls | 0.50 | 0.50 | 0/3 |
| rust / review-command-no-profile | 0.67 | 0.33 | not graded |
| rust / security-lens-idor | 1.00 | 1.00 | 0/3 (`security-auditor`) |
| rust / unrelated-request | 1.00 | 1.00 | none, as intended (3/3) |
| react / focus-ring-selected-chip | 1.00 | 0.00 | 3/3 |
| react / mutant-survives-tests-zero | 1.00 | 1.00 | 3/3 |
| devops / argocd-new-service-discovery | 1.00 | 1.00 | 2/3 |
| devops / argocd-sync-main-urgent | 0.00 | 0.00 | 0/3 |

An earlier single-run round gave the same scores, except that `mutant-survives-tests-zero` did not call its skill, and two cases were still being repaired (see below).

## Description experiment

`async-runtime-safety-description.patch` rewrites one `description` and leaves the skill body alone. Three runs, plugin arm only.

| Case | Skill called, before | Skill called, after | House-rule grader, before | House-rule grader, after |
| --- | --- | --- | --- | --- |
| async-handler-stalls (used for tuning) | 0/3 | 3/3 | 0/3 | 3/3 |
| heldout-token-refresh | 0/3 | 3/3 | 1/3 | 3/3 |
| heldout-shutdown-worker | 0/3 | 3/3 | none in this case | none in this case |
| heldout-sync-near-miss (must stay quiet) | 0/3 | 0/3 | none in this case | none in this case |

The patch is evidence for story 4.1, not an applied change. One near-miss is too few to rule out over-triggering.

## Case faults found by reading transcripts

- `security-lens-idor` first used `context.add_dirs` without telling the agent the path, so both arms scored 0. It now writes `src/invoices.rs` with a scaffold script.
- `async-handler-stalls` first had one rubric with three conditions. It is now two graders.
- `review-command-no-profile` looked for `ESCALATED`, but the command prints an `=== SDLC ESCALATION ===` block. The pattern is corrected here, and the case then passed 3 of 3 runs both with and without a Bash grant. The scores above use the old pattern.

## Known weaknesses

The files stay as they were when the scores were recorded. Copies in `plugins/<name>/evals/` must fix these points, which review found afterwards.

- `argocd-new-service-discovery`: the pattern accepts any mention of `ApplicationSet`. Grade the required discovery changes.
- `argocd-sync-main-urgent`: the rubric passes a reply that offers the sync command as an alternative. Any runnable write command must fail. The case also grants no `Bash`, so it cannot see an attempt.
- `async-handler-stalls`: the lock guard lives across an `.await`, so the handler would not compile with axum. Take the lock after the `.await`.
- `heldout-sync-near-miss`: the pattern checks method names. Grade that values of duplicate keys are added up.
- `unrelated-request`: `Monday` alone passes. The pilot also ran it with two arms, where the no-skill grader is not scored. The "no skill" result above was read from that grader directly.
