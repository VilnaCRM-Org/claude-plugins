# GitOps write path

Test and prod change through git and nothing else. This page states who writes what, how a change reaches each environment and how an agent verifies it.
The skill [gitops-promotion](../skills/gitops-promotion/SKILL.md) applies it;
[the platform contract](platform-contract.md) names the files and statuses, and [the profile schema](profile-schema.md) holds the context keys.

## Ownership

- The org GitHub App writes `deploy/chart/release.yaml` through the release pull request that `release-pr.yml` opens after a service repository publishes its signed chart. The App merges the release pull request and the flag kill pull requests, and it moves the protected `deploy/prod` ref.
- The agent opens pull requests that change code, chart content, platform values, flag files, route files and add-on pins. It never writes a release file, never moves a ref and never merges.
- A maintainer or the org App merges an agent pull request after its required checks are green.

## Path to test and prod

1. A service pull request is merged. The service repository publishes the signed chart and the image by digest.
2. The org App opens and merges the release pull request. Argo CD syncs test, and the Rollouts canary runs there with automatic rollback.
3. After the soak in test and a green end-to-end run, only the org App fast-forwards `deploy/prod`. Promotion is the release pull request path; there is no second write path, because flag changes are pull requests on the flag files.

The agent opens a pull request as a draft and marks it ready when the status `BMAD FR/NFR Review Gate` and, where the repository has a platform, `devops-sdlc/static-gates` are `success` on its head.
It does not wait for the release pull request: a ready service pull request with the release pending ends the run `SUCCESS` with a hand-off note.

## Required checks

The commit status `BMAD FR/NFR Review Gate` is a required check on the plugin repository and on every governed repository, together with `devops-sdlc/static-gates` where the repository has a platform.
`scripts/fr_nfr_gate.py` posts it on the head SHA of a pull request: `success` only at zero new findings, `failure` on any finding or error.
The gate fails closed, so a missing bundle, a reviewer crash or a timeout leaves the status red. A pull request that the org App authors is outside the gate and posts no status.

- Every governed repository has a default-branch ruleset that requires a pull request and the statuses that apply (the FR/NFR gate everywhere, `devops-sdlc/static-gates` where the repository has a platform), with no bypass actor except the org App. The setup preflight proves it.
- A run reaches `SUCCESS` only when the status is `success` on the head SHA, and the release gate of the plugin records it before 0.2.0 ships.
- The workflow template that posts the statuses, with its variables and permission rules, is in [the gitops-promotion skill](../skills/gitops-promotion/SKILL.md).

## Verification

- Agents get a read-only kubeconfig for the main and rehearsal clusters. The preflight proves that `kubectl auth can-i --list` shows no write verb and that the rulesets of a governed repository allow no bypass actor except the org App.
- Verification uses `kubectl get`, `describe`, `logs` and `top`, Argo CD read calls and queries of VictoriaMetrics, VictoriaLogs and Alertmanager through `observe.py`.
- Local k3d is fully writable; every cluster mutation outside it is forbidden.

## Forbidden

- `gh pr merge`, a merge endpoint, a ruleset or branch-protection write, a workflow dispatch, and a push to a default branch, to `deploy/prod` or to a `prod/*` tag.
- Direct cluster mutation on the main or rehearsal cluster: `apply`, `patch`, `delete`, `edit`, `scale`, a manual Rollout promotion or an Argo CD sync.
- A hosting-layer apply by an agent: Pulumi changes are applied by the hosting pipeline in CI after a human approval in `infra-rehearsal` or `infra-main`.
