---
name: drift-management
description: "Use when comparing the running cluster and the hosting layer with what git declares, or when planning how a drift is reconciled. NOT for an active outage (use incident-response), a release revert (use gitops-promotion) or the Pulumi stack changes themselves (use python-pulumi)."
---

# Drift management

Drift is a difference between git and the running state. Git is the source of truth, so a drift is fixed in git or reverted to git, never accepted silently. The agent reads two drift signals and answers with a pull request: the Argo CD state of the cluster and the Pulumi drift result that CI left in the preview artifact. It never syncs, refreshes against a provider or edits a live resource.

## Profile keys consumed

- `contexts`: the read-only cluster contexts used for `kubectl get`.
- `observability.endpoints.<env>`: the endpoints that `observe.py query` may call, including the Argo CD read API.
- `platform_repo`, `hosting_scope`: the platform repository and the preview artifact name that `hosting_scope.py fetch` downloads.
- `make.*`: the `pulumi_validate` target is the credential-free offline validation of the Pulumi project, and the `contract_lint` target runs the contract lints over the rendered sets.
- `engines`: only `pulumi`; any other engine is `BLOCKED`.

Read [the backend contract](../AI-AGENT-GUIDE.md#claude-and-codex-backend-contract) before running a helper. If profile validation fails, report `BLOCKED` and run no repository command.

## Applicability gate

Apply when the task compares deployed state with declared state or plans a reconciliation. Otherwise record `SKIPPED` with the unmatched trigger. An outage goes to `incident-response`, a revert of a release to `gitops-promotion`, and a stack change to `python-pulumi`. Every skill receives a verdict; there is no silent skip.

## Signal 1: Argo CD state

- Read the application list through the Argo CD read API with `observe.py query --env ENV --endpoint NAME --path /api/v1/applications --allow-network`, where ENV is the environment and NAME an endpoint of `observability.endpoints.<env>`, or `kubectl get applications` with the read-only kubeconfig.
- `OutOfSync` means the live state differs from git. Record the application, the resources that differ and the time since the first difference.
- `Degraded`, `Missing` and `Unknown` health are separate findings.
- A workload or Service that is not tracked by any application (no Argo CD tracking metadata) is a manual resource and a finding. Cluster-scoped platform resources and other kinds are not judged by a label.
- Self-heal and prune settings are read from the application manifest and are never changed to hide a drift.

## Signal 2: Pulumi drift result

- Never hold a state backend or provider credential: the agent never runs `pulumi refresh` or `pulumi preview`.
- The drift result is the preview artifact that the platform repository CI produced for the head commit. Fetch it with `hosting_scope.py fetch --repo R --sha S --profile F --out DIR --allow-network`, then check it offline with `hosting_scope.py check DIR --profile F`.
- A missing artifact is `not run (preview artifact missing)` and the run ends `ESCALATED`. A preview that shows a change on an unchanged commit is a drift finding. When an apply from an open pull request explains it, name that pull request and compare the steps with its approved preview; every other step stays drift; a resource outside the allowed hosting scope is a blocking finding.
- The second run with `--expect-no-changes` happens only in the protected environments and its record is read, never started.

## Reconciling

1. Decide which side is right. The default is git: the live change is reverted by Argo CD from git after a pull request or by the existing automated sync.
2. If the live change is wanted, a pull request brings it into git (manifest, values or Pulumi code) and passes the gates. Pulumi code is changed through `python-pulumi`.
3. A change made by hand on a hosted target is never repeated or kept; record who and when if the audit trail shows it, and open the pull request.
4. A dashboard, rule or DNS record that exists only in a UI or dashboard is drift and is declared in code (`observability`, `cloudflare-edge`).

Never run `argocd app sync`, `kubectl apply`, `patch`, `edit` or `delete`, never edit a live resource and never use `ignoreDifferences` or a prune exception to hide a finding.

## Procedure

1. List the Argo CD applications and their sync and health state; list the manual resources by label.
2. Fetch the preview artifact of the head commit and check it offline; run the `pulumi_validate` target for a Pulumi change.
3. Run the G2 and G8 gates over the rendered sets when manifests changed.
4. Write each reconciliation as a pull request with the drift evidence and the decision of which side is right.
5. Return `PASSED`, `FAILED`, `SKIPPED`, `BLOCKED` or `ESCALATED` with the artifacts read. A drift that needs a human step names its owner role.

## Related skills

Use `gitops-platform` for the Argo CD setup, `python-pulumi` for stack code, `incident-response` for an outage, `gitops-promotion` for releases, `backup-recovery` for data and [the decision guide](../SKILL-DECISION-GUIDE.md) for the rest.
