# Epic 8 measurements

Recorded by Story 8.53 at the landing of Epic 8, before Epic 5 starts. The figures come from `python3 -I tests/component_state.py check --epic 8` and `component_state.py budget`, run on the tree that holds Stories 8.1 to 8.52. Nothing in this file lowers a ceiling: the 746,000-byte additive ceiling still applies, and the 878,000 and 816,000 figures apply after Epic 5 (NFR-34).

## Landing counts

`check --epic 8` exits 0 and prints `LANDING: 35 skill folders, 37 of 37 components covered, 10 scripts and 14 test modules of Epic 8`.

| Count | Found | Plan |
| --- | --- | --- |
| Skill folders | 35 | 35 |
| Retained skills | 14 | 14 |
| Skills of Epic 4 | 10 | 10 |
| Skills of Epic 8 | 11 | 11 |
| Components with one section in their owning skill | 37 | 37 |
| Epic 8 scripts | 10 | 10 |
| Epic 8 test modules | 14 | 14 |

The chain `test_devops_tool.py` (Stories 2.6 and 8.34) and `test_component_state.py` (Stories 8.2, 8.52 and 8.53) adds no module to these counts. The story ids of the first plan are unchanged: 0 of its 71 ids changed or were removed (NFR-26).

## Bytes per skill

| Skill | Group | Bytes | Bound |
| --- | --- | --- | --- |
| `alert-path` | Epic 8 | 14,490 | 15,500 |
| `backup-recovery` | retained | 7,516 | none |
| `bmad-autonomous-planning` | retained | 8,855 | none |
| `cloudflare-edge` | Epic 8 | 23,000 | 23,000 |
| `cluster-operations` | Epic 8 | 21,316 | 22,000 |
| `contabo-hosting` | Epic 8 | 23,132 | 25,000 |
| `cost-optimization` | retained | 7,947 | none |
| `delivery-and-rollback` | retained | 8,575 | none |
| `drift-management` | retained | 7,874 | none |
| `edge-gateway` | Epic 8 | 11,943 | 12,500 |
| `environment-lifecycle` | retained | 8,260 | none |
| `evidence-and-coverage` | retained | 10,636 | none |
| `feature-flags` | Epic 4 | 12,235 | 20,500 |
| `gitops-platform` | Epic 8 | 12,279 | 14,000 |
| `gitops-promotion` | Epic 4 | 16,230 | 17,000 |
| `helm-chart-conventions` | Epic 4 | 15,127 | 34,000 |
| `incident-response` | retained | 7,458 | none |
| `infrastructure-best-practices` | Epic 8 | 4,904 | 7,000 |
| `infrastructure-quality` | retained | 11,997 | none |
| `k3s-cluster` | Epic 8 | 16,885 | 17,000 |
| `k8s-qa` | Epic 4 | 6,630 | none |
| `k8s-static-gates` | Epic 4 | 6,907 | none |
| `local-stack` | Epic 4 | 10,999 | 20,000 |
| `messaging-and-cache` | Epic 8 | 12,204 | 12,500 |
| `observability` | retained | 9,519 | none |
| `observability-stack` | Epic 8 | 18,304 | 24,000 |
| `platform-contract` | Epic 4 | 6,382 | none |
| `postgres-platform` | Epic 8 | 17,991 | 18,000 |
| `progressive-delivery` | Epic 4 | 13,295 | 25,500 |
| `python-pulumi` | retained | 10,089 | none |
| `security-iam` | retained | 9,829 | none |
| `state-migration` | retained | 12,355 | none |
| `supply-chain` | Epic 4 | 15,683 | 32,500 |
| `terraform-terraspace` | retained | 9,606 | none |
| `zero-downtime-database` | Epic 4 | 5,607 | none |
| Total of the 35 skill files | | 416,059 | |

The two guides in `skills/` add 35,346 bytes (`AI-AGENT-GUIDE.md`) and 16,917 bytes (`SKILL-DECISION-GUIDE.md`).

## Corpus and headroom

| Figure | Bytes |
| --- | --- |
| Corpus read on the judge-snapshot path (52 components) | 612,528 |
| Additive ceiling of ADR-46 | 746,000 |
| Headroom under the additive ceiling | 133,472 |
| Largest composed request (the whole corpus, the only whole-corpus path) | 612,528 |
| Loader cap `MAX_CONTEXT` of `agent_cli` | 890,000 |
| Headroom of the largest request under the loader cap | 277,472 |

## Tokens of the corpus

The corpus of 612,528 bytes is 120,104 tokens at 5.1 bytes per token, 153,132 at 4.0 and 204,176 at 3.0. At 3.0 bytes per token that is 68.1 percent of the assumed 300,000-token window, which is why a stage session loads a selection and not the corpus (ADR-46).

## Budget of the worst-case sessions

Both sessions were measured with `component_state.py budget` over a selection. The fixed part is `commands/do-sdlc.md`, `agents/infrastructure-implementer.md` and the two guides (71,287 composed bytes, which include the per-file chunk headers that `agent_cli.component_chunk` adds; the four files alone are 71,138 bytes on disk). The per-session ceiling is 540,000 bytes (NFR-37).

| Session | Bytes composed | Headroom | Tokens at 5.1 / 4.0 / 3.0 | Window share at 5.1 / 4.0 / 3.0 |
| --- | --- | --- | --- | --- |
| All 16 owning skills, `infrastructure-best-practices` and the fixed part | 332,020 | 207,980 | 65,102 / 83,005 / 110,674 | 21.7 / 27.7 / 36.9 percent |
| Two layers: `k3s-cluster`, `contabo-hosting`, `cluster-operations`, `cloudflare-edge`, `edge-gateway` and the fixed part | 167,764 | 372,236 | 32,895 / 41,941 / 55,922 | 11.0 / 14.0 / 18.6 percent |

The planned upper bound of 483,300 bytes adds the best-practice selection and an allowance of 40,000 bytes for gate and base skills. The measured session without them is 332,020 bytes, so the bound still holds with room to spare.

## Stored fixtures (NFR-29)

The Epic 8 fixtures hold 69 files and 90,174 bytes against the limits of 120 files and 600,000 bytes. The split per glob of the manifest:

| Glob | Files | Bytes |
| --- | --- | --- |
| `tests/fixtures/crd-schemas/**/*` (schemas) | 38 | 46,955 |
| `tests/fixtures/k3d-recorded/**/*` (recorded outputs) | 19 | 11,373 |
| `tests/fixtures/profiles/companions/**/*` and `tests/fixtures/profiles/mcp/**/*` (profile fixtures) | 7 | 19,803 |
| `tests/fixtures/registry/**/*` (registry fixtures) | 3 | 5,963 |
| `tests/fixtures/org-plan-ids.txt` | 1 | 4,172 |
| `tests/fixtures/version-literals.allow` | 1 | 1,908 |
| `tests/fixtures/profiles/infra/**/*`, `drill-samples`, `seaweedfs` and `webhook-receiver` | 0 | 0 |

The four globs with no stored file keep their budget free for the later stories that generate those fixtures at test time.

## Runtime rows

The rows R5, R5-cluster, R6 and R7 run only in the dispatch jobs of `repo/.github/workflows/devops-k8s-fixtures.yml` (Story 8.52), one cluster at a time. Each job prints its time and memory through `addon_proof.py measure`.

This landing was prepared on a host without a container runtime, so no row was run here and no time is invented; each row reads `not run (no container engine)`, the state the plan gives it.

Story 8.53 is owner-deferred until the `devops-k8s-fixtures` jobs are dispatched and their `addon_proof.py measure` times are copied into this table; the four rows below stay `not run (no container engine)` until then and carry no number. Recording each measured time is an owner deferral, escalated to the owner: the owner dispatches the jobs and copies the `addon_proof.py measure` times into the table. Story 8.53 is not counted as done, and neither is the epic, until the measured column is filled.

| Row | Budget (minutes) | Measured time |
| --- | --- | --- |
| R5 | 25 per add-on | not run (no container engine) |
| R5-cluster | 40 | not run (no container engine) |
| R6 | 25 per proof | not run (no container engine) |
| R7 | 12 | not run (no container engine) |

A row that exceeds its budget ends `not run (timeout)` and its cluster is deleted (NFR-27, NFR-28).
