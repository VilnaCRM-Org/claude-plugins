---
name: backup-recovery
description: "Use when assessing database backups, restore drills, RPO and RTO or disaster recovery of the cluster data. NOT for the etcd snapshots and cluster-reset restore (use cluster-operations), the CloudNativePG chart itself (use postgres-platform) or a schema change (use zero-downtime-database)."
---

# Backup and recovery

Backup is proven by a restore, not by a schedule. The data tier keeps its state in the CloudNativePG cluster, which archives write-ahead log and base backups with the pgBackRest plugin to a Cloudflare R2 bucket.
The agent reviews the backup configuration and the drill records and opens pull requests. A human performs every restore and every key step; the agent never restores, never reads a backup and never dispatches a drill.

## Profile keys consumed

- `drills.pitr-restore`: the records of the point-in-time restore drill, with artifact name, `max_age_days` and `required_from` phase. A `max_age_days` may only be tightened.
- `make.*`: the `datatier_proof` target is the local proof of the data tier (failover and restore against an in-cluster S3 store in place of R2), and the `drill_evidence` target runs `drill_evidence.py check` over the recorded drill artifacts. A `null` value reads `not run (capability absent)`.
- `components.phase`: the phases that are declared; a section of a component outside them is `not applicable (phase)`.
- `contexts`: the read-only context used for `kubectl get`.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper. If profile validation fails, report `BLOCKED` and run no repository command.

## Applicability gate

Apply when the task assesses database backups, restore drills, RPO, RTO or disaster recovery. Otherwise record `SKIPPED` with the unmatched trigger. The etcd snapshot belongs to `cluster-operations`, the operator and Pooler to `postgres-platform`. Every skill receives a verdict; there is no silent skip.

## What is backed up

- The CloudNativePG cluster archives its write-ahead log continuously and takes base backups on a schedule through the pgBackRest plugin, to an R2 bucket. The schedule, retention and bucket names are read from the chart values and never stated here.
- The R2 credential is a sealed secret scoped to the backup bucket (no delete on a locked copy). The agent never reads, prints, seals or rotates it.
- Point-in-time recovery needs an unbroken write-ahead log archive; an archive gap or a failing archive command is a blocking finding.
- State that is rebuilt from git (manifests, rules, dashboards) is not backed up; the cluster itself is covered by the etcd snapshots of `cluster-operations`.

## Restore drills

- A restore drill recovers a base backup plus the write-ahead log into a scratch cluster and compares a row count and a checksum with the source. It runs in the platform repository CI or by a human, never by the agent.
- Each drill leaves an artifact. The agent reads it with `drill_evidence.py check`; a missing or stale record is `not run (drill evidence missing)` and a required row that did not run ends the run `ESCALATED`.
- RPO is the age of the newest archived segment and RTO is the measured duration of the last drill. Both come from records and telemetry, never from an assumption.
- Local proof with the `datatier_proof` target shows that the procedure works; it does not prove the real R2 bucket, and only the fresh drill record does.

## Alerts

An alert fires when the last base backup is older than the age set in the rule file, when the archive command fails or lags, or when a drill record is older than `max_age_days`. The rule is a file in git with a `promtool test rules` case; `observability` owns the rule form.

## Refused for the agent, always

- Never run a restore, a promotion or a backup by hand, and never run a `pgbackrest` or `psql` command against a hosted cluster.
- Never read, print, seal or rotate a database password, an R2 token or a key.
- Never weaken a retention, a synchronous setting or an alert to pass a check, and never dispatch a workflow.

## Procedure

1. Read the backup configuration of the cluster values and the Pooler, and the alert rules, as files.
2. Run the G2 and G6 gates through the make targets, and the mapped `datatier_proof` target for a changed component.
3. Read the drill records through the mapped `drill_evidence` target, or run `drill_evidence.py check PROFILE RECORDS CLUSTER NOW PHASE COMPONENTS` with the profile file, the records directory, the cluster name, the head commit date, the phase and the comma-separated touched components; compare the age of each with `max_age_days`.
4. Read live state only through `kubectl get` and `observe.py query` (the backup and archive series).
5. Write any fix as a pull request; the human steps (the restore, the bucket and token steps, the drill dispatch) are named in it with their owner role.
6. Return `PASSED`, `FAILED`, `SKIPPED`, `BLOCKED` or `ESCALATED` with the artifacts read.

## Related skills

Use `postgres-platform` for the operator and the archive configuration, `cluster-operations` for the etcd snapshots, `zero-downtime-database` for schema changes, `incident-response` for an active outage, `drift-management` for manual changes and [the decision guide](../SKILL-DECISION-GUIDE.md) for the rest.
