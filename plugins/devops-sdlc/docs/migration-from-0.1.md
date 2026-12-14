# Migrating from 0.1.0 to 0.2.0

Release 0.2.0 replaces the Terraform, Terraspace and Pulumi infrastructure plugin with the Kubernetes platform plugin.
The repository profile changes from a JSON file to a YAML file of schema version 2, eight commands and ten agents remain under new contracts, and the retired components are gone.
This page lists the migration steps and every value that version 2 cannot hold.

## What changed

| Area | 0.1.0 | 0.2.0 |
| --- | --- | --- |
| Profile | `.claude/devops-sdlc.json`, one object per target with stack types and commands | `.claude/devops-sdlc.yml`, schema version 2, [the profile schema](profile-schema.md) |
| Engines | Terraform, Terraspace and Python/Pulumi | Helm, Kustomize, Tilt, k3d, platform and Pulumi targets; hosting stays Pulumi, applied only by the hosting pipeline |
| Commands | Raw argument vectors per stage | Bare `make` target names only, mapped under `make.*` |
| Write path | Previews with credentials and preview authorization | Git only, [the GitOps write path](gitops-write-path.md); no agent preview or apply |
| Result | A free-form report | One [result record](result-record.md) on every path |
| Review gate | Review notes in the pull request | The required status `BMAD FR/NFR Review Gate`, [the platform contract](platform-contract.md) |

## Steps

1. Update the plugin to 0.2.0 and start a new session.
2. Keep the old JSON profile where it is. Run `/devops-sdlc:do-sdlc-setup` on the default branch. Setup finds only the old file, converts it and prints every dropped value; it never reads the JSON file again once the YAML file exists.
3. To run the conversion by hand, use the helper with the trusted interpreter of the [backend contract](../skills/AI-AGENT-GUIDE.md#claude-and-codex-backend-contract):

   ```bash
   "$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/migrate_profile.py" --json .claude/devops-sdlc.json --out .claude/devops-sdlc.yml
   ```

4. Read the printed `degrade_notes:` lines. Each one names a value that was not carried over and says why. Map the capability by hand only through a reviewed `make` target, never through a raw command.
5. Validate the result with `scripts/validate_profile.py`; it must print `VALID`. The converter already filled the keys the old profile never had (platform contract path, contexts, models, versions) from the shipped defaults; review them, set the values of your platform, and resolve versions with `scripts/pin_versions.py`.
6. Commit the YAML profile and the governance block that setup writes into `CLAUDE.md` and `AGENTS.md`. The old JSON file stays where it is and is never read again, as the setup command states.
7. Add the required checks `BMAD FR/NFR Review Gate` and `devops-sdlc/static-gates` to every governed repository, as described in [the GitOps write path](gitops-write-path.md). The setup preflight verifies the rulesets.
8. The `devops.py` helper no longer defaults to `.claude/devops-sdlc.json`: pass `--profile .claude/devops-sdlc.yml` on every call, because the old JSON path is not read.
9. Run `/devops-sdlc:do-sdlc` on an issue of the repository. A finished run posts one result record.

## Rules of the conversion

- `targets[].stack_type` becomes `kind`; `id` and `root` are kept.
- A command `["make", X]` becomes the value of the matching `make.*` key only when X is a bare target name. The validate stage of a Pulumi target maps to `make.pulumi_validate`, unless the command needs credentials (see the dropped values). The test stage maps to `make.stack_test` only when the make target name of the command says `e2e` or `end-to-end`.
- The result always validates, and a second run on the same input writes the same bytes. Exit 1 means nothing can be migrated because the result does not validate, for example because only Terraform or Terraspace targets were present and no target remains; no file is written.
  A profile that keeps a Helm target alone migrates with exit 0. Exit 2 is a usage error or an input that is not a 0.1.0 profile.

## Dropped values

Nothing is dropped silently: each of these is printed as one `degrade_notes:` line, passed through the redaction filter first.

| Dropped value | Reason |
| --- | --- |
| Every target of the Terraform and Terraspace engines | Version 2 has no such engine; hosting is Pulumi and the cluster is Kubernetes |
| Every command that is not a bare `make` target | Version 2 holds only target names, so no raw command reaches a shell |
| The `check`, `security` and `preview` commands | No matching key exists; the static gates and the hosting scope check replace them |
| A unit-test command of the test stage | Only an end-to-end target maps to `make.stack_test` |
| Every credentialed command, at every stage, validate included | The plugin holds no cloud or Pulumi credential and starts no engine; previews are read offline from the CI artifact |
| Every environment entry: `stack`, `account_id`, `region` and `backend` | Cluster contexts and the hosting scope replace them; unknown values are recorded as unresolved, never guessed |

## Removed components

The retired agents, skills and the preview authorization document are not replaced one for one.
Their work moved as follows: infrastructure review to the `k8s-quality-reviewer` and `rollout-safety-reviewer` agents, QA to `k8s-qa-tester`, delivery and rollback to the `gitops-promotion` and `progressive-delivery` skills, and state work to the `zero-downtime-database` skill.
The list of retired names lives in `tests/component_manifest.json`.

## Open items after the migration

- The notes of the conversion are the checklist: resolve each one or accept it in the pull request.
- The bootstrap waiver for gate R3 is a protected profile key that only a maintainer adds, with the approval label; see [the profile schema](profile-schema.md).
