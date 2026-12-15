# Re-scope comment for bootstrap-infrastructure #307

This is the template that `/do-sdlc-issue --rescope vilnacrm-org/bootstrap-infrastructure#307` posts. The command appends it as one comment that starts with the marker `<!-- do-sdlc-rescope -->`, updates that same comment on a second run, and never edits the body of the issue.
When the issue cannot be read, the run records `degrade_notes: "#307 body unreadable"`, posts no comment and never guesses the checklist; the run that executes the re-scope then ends `ESCALATED` with `owner` the maintainer who can grant access to the repository.

The text between the two rules is the comment body; the comment posted on 2026-12-14 also carries a footer that this command does not write, and a re-run of the command replaces it.

---

<!-- do-sdlc-rescope -->
## Re-scope to the org platform plan

This tracker is the one the org platform plan supersedes. The plan is now the reference: the bootstrap-infrastructure PR #311 and its folder `specs/issue-307-k8s-native-platform/`. This comment adds to the issue and changes none of its text.

**Hosting.** Hosting is Contabo k3s: three Cloud VPS 8 nodes running HA k3s, test and prod as per-service namespaces on one cluster, plus one rehearsal node. Edge and DNS are Cloudflare Free with Tunnel, Access and R2.
There is no cloud-managed Kubernetes: no EKS, EC2, ECR or CloudFront, and no AWS data to migrate, because the AWS test and prod accounts were emptied. The hard budget cap is 125 USD a month including VAT.

**Infrastructure as code.** New hosting definitions are Pulumi (Python) on Contabo, Cloudflare and GitHub, with the state in Pulumi Cloud Free and no AWS type allowed. The Contabo provider runs through the Terraform bridge.
One pipeline goes from empty accounts to a serving cluster, and a second run makes no change.

**Images.** Images go to GHCR by digest, signed with cosign, with SBOM and provenance.

**Added in-cluster work.** Argo CD and Argo Rollouts, GO Feature Flag with OpenFeature, VictoriaMetrics, VictoriaLogs and Perses for observability, agentgateway with a Traefik fallback, cert-manager, Sealed Secrets, the sigstore policy-controller, CloudNativePG on PostgreSQL 19, Kafka as a plain StatefulSet and Valkey.

**Deliverables.** The platform repository (bootstrap-infrastructure) and the local stack, k3d with Tilt, are deliverables of this work.

**Phases.** Split the work by the org phases P0 to P5. The first full-stack end-to-end run depends on api-gateway-service#17.

**Full-stack gate.** `make stack-test` is a required gate for the repositories the devops-sdlc plugin governs. The php, rust and react sibling plugins adopt it as a required gate in org phase P3 or, at the latest, when the team lead plugin exists.

---

## Checks

- The marker occurs once in the comment and once among the comments of the issue after two runs.
- Every statement above is present: the org platform plan as the reference, Contabo k3s with Cloudflare Free and no cloud-managed Kubernetes, the added in-cluster work, the platform repository and the local stack as deliverables, the phases P0 to P5, the dependency on api-gateway-service#17, the
  sibling plugins adopting `make stack-test` and that new hosting definitions are Pulumi.
