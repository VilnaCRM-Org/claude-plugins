# Re-scope comment for notification-service #26

This is the template that `/do-sdlc-issue --rescope vilnacrm-org/notification-service#26` posts. The command appends it as one comment that starts with the marker `<!-- do-sdlc-rescope -->`, updates that same comment on a second run, and never edits the body of the issue.
The comment is posted only after the owner of this tracker has recorded an acknowledgment on the issue; until then the run records `degrade_notes: "#26 owner acknowledgment pending"`, posts nothing and ends `ESCALATED` with `owner` the maintainer who can obtain it.
The product goal K12 needs both comments, so it is met by a follow-up run after the acknowledgment is on the issue; nothing is guessed meanwhile.

The text between the two rules is the comment body; the comment posted on 2026-12-14 also carries a footer that this command does not write, and a re-run of the command replaces it.

---

<!-- do-sdlc-rescope -->
## Re-scope to the org platform plan

This tracker predates the org platform plan. The plan is now the reference: the pull request vilnacrm-org/bootstrap-infrastructure#311 and its folder `specs/issue-307-k8s-native-platform/`. This comment adds to the issue and changes none of its text.

**Hosting.** Hosting is Contabo k3s: three Cloud VPS 8 nodes running HA k3s, test and prod as the namespaces `notification-service-test` and `notification-service` on one cluster, plus one rehearsal node. Edge and DNS are Cloudflare Free with Tunnel, Access and R2.
There is no cloud-managed Kubernetes: no EKS, EC2, ECR or CloudFront, and no AWS data to migrate. The hard budget cap is 125 USD a month including VAT.

**Images.** Images go to GHCR by digest, signed with cosign, with SBOM and provenance.

**Added in-cluster work.** Argo CD and Argo Rollouts, GO Feature Flag with OpenFeature, VictoriaMetrics, VictoriaLogs and Perses for observability, agentgateway with a Traefik fallback, cert-manager, Sealed Secrets and the sigstore policy-controller.

**What the issue already covers.** Kafka, GHCR signed images, a Helm chart, HPA and the removal of the AWS load-test runner stay as written.
The delta is GitOps delivery, Rollouts, GO Feature Flag with OpenFeature, in-cluster observability, the local stack, cosign verification and the standard metric names (the service has no Prometheus or OTel yet, tracker #21). Kafka is the plain StatefulSet of the org plan, not an operator.
Rate limiting stays the job of the API gateway. The single-partition Kafka topic and the SSE streams need explicit drain and replica notes.

**Deliverables.** The platform repository (bootstrap-infrastructure) and the local stack, k3d with Tilt, are deliverables of this work, not assumptions.

**Phases.** Split the work by the org phases P0 to P5. The first full-stack end-to-end run depends on api-gateway-service#17.

**Full-stack gate.** `make stack-test` is a required gate for the repositories the devops-sdlc plugin governs. The php, rust and react sibling plugins adopt it as a required gate in org phase P3 or, at the latest, when the team lead plugin exists.

---

## Checks

- The marker occurs once in the comment and once among the comments of the issue after two runs.
- Every statement above is present: the org platform plan as the reference, Contabo k3s with Cloudflare Free and no cloud-managed Kubernetes, the added in-cluster work, the platform repository and the local stack as deliverables, the phases P0 to P5, the dependency on api-gateway-service#17 and the sibling plugins adopting `make stack-test`.
