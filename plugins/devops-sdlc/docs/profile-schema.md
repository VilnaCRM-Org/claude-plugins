# DevOps SDLC repository profile, version 2

The version 2 profile is the YAML file `.claude/devops-sdlc.yml`. It is read by `scripts/validate_profile.py`, which prints `VALID` and exits 0, or prints one `VIOLATION: <key>: <reason>` line for each finding and exits 1. Other scripts call `load_profile()` from the same module, which returns the parsed profile or raises `ProfileError` with the findings.

This document is the version 2 schema. It replaced the description of the version 1 JSON profile when the setup command was rewritten; `scripts/migrate_profile.py` converts a 0.1.0 `.claude/devops-sdlc.json` and reports every value that version 2 cannot hold. The repository identity the other commands bind to is `project.repo`, next to `project.name`.

```text
python3 -I scripts/validate_profile.py [--profile FILE] [--repo DIR]
```

Without `--profile` the file is `<repo>/.claude/devops-sdlc.yml`. A file that is missing, unreadable or outside the YAML subset of `scripts/miniyaml.py` is reported as `VIOLATION: profile: cannot read: <reason>`.

## Top-level keys

Every key below is allowed, any other key is a violation named after the key. The required keys must be present.

| Key | Required | Rule enforced by this version |
| --- | --- | --- |
| `schema_version` | yes | The integer `2`. |
| `project` | yes | Exactly `project.name` (non-empty, at most 160 characters) and `project.repo` (`owner/name`). |
| `targets` | yes | 1 to 100 mappings with `id`, `kind` and `root`. |
| `make` | yes | Every make key listed below, each a bare target name or `null`. |
| `quality` | yes | Tighten-only gate values. |
| `scale` | yes | Tighten-only thresholds and glob lists. |
| `platform_contract` | yes | A repository-relative path. |
| `contexts` | yes | The lists `local`, `main` and `rehearsal`. |
| `engines` | yes | A list that holds only `pulumi`. |
| `models` | yes | The four model-routing keys. |
| `versions` | yes | Exact versions with a resolution date; may be empty. |
| `platform_repo`, `org_app`, `observability`, `flags`, `images`, `rollout`, `wait`, `hosting_scope`, `verification`, `bootstrap`, `capabilities`, `versions_unverified` | no | Known keys. The rules of each are in the section Rollout, bootstrap, hosting scope and wait below; `observability` and `verification` have no value rules. |
| `components`, `drills`, `cost`, `runner` | no | Known keys of the infrastructure component work. The rules are in the section Components, drills, cost and runner below. |
| `companions`, `best_practices`, `mcp` | no | Known keys of the outside-content policy. The rules are in the section Companions, best practices and MCP servers below. |

## Targets

| Field | Rule |
| --- | --- |
| `id` | 1 to 80 letters, digits, dots, underscores or hyphens, starting alphanumeric, unique in the list. A duplicate is `VIOLATION: targets[N].id`. |
| `kind` | One of `helm`, `kustomize`, `tilt`, `k3d`, `platform`, `pulumi`, `policy`. |
| `root` | A repository-relative path; `.` is allowed. No absolute path, `~` prefix, backslash or `..` component. |

## Make targets

The `make` mapping holds exactly these keys: `helm_lint`, `helm_template`, `kubeconform`, `kube_linter`, `policy_test`, `trivy_config`, `trivy_image`, `trivy_fs`, `promtool`, `conftest`, `contract_lint`, `k3d_up`, `deploy_local`, `rollout_dryrun`, `shadow_e2e`, `stack_up`, `stack_test`, `stack_logs`, `stack_down`, `k3d_down`, `ci_list` and `pulumi_validate`.

Five more keys are optional and follow the same value rule: `host_static`, `addon_proof`, `datatier_proof`, `pipeline_proof` and `drill_evidence`. A target name passes. A raw command (a space, a shell metacharacter or a path) exits 1 naming the key. The schema version stays 2.

Two contracts of the QA make targets are fixed here. `make.kubeconform` receives the pinned schema directories of `quality.crd_families` in the variable `QA_SCHEMA_DIRS`, comma separated.

`make.host_static` renders the host templates to `target/do-sdlc/host/`, one `k3s-config.yaml` and one or more `*.nft` files, which `host_check.py flags` and `host_check.py nft` then read.

The `cost` row of the static run checks the cap with `cost_check.py money` whenever the profile has a `cost` block, and adds the capacity check when `--sizes` names a sizing file.

- A value is a bare make target name: letters, digits, dots, underscores and hyphens, starting alphanumeric.
- A value with a space, `;`, `&&`, `|` or `$` is a raw command and is refused.
- A value with `/` or a backslash is refused as a path separator.
- `null` is valid and means the capability is absent. It is never replaced by a raw command, and a gate that needs an absent capability is recorded as not run.

## Quality and scale (tighten-only)

A profile may equal or tighten these values and never loosen them.

| Key | Rule |
| --- | --- |
| `quality.max_trivy_high_critical`, `quality.max_kube_linter_findings`, `quality.max_policy_failures` | Non-negative integers, at most `0`. |
| `quality.required_gates` | A list that contains every default gate: `G1` to `G8`, `R1`, `R2`, `RS`, `R3`, `R4` and `fr-nfr-gate`. Extra entries are allowed. |
| `quality.crd_families` | Optional list of `{name, group, kinds, schema_dir, date}`. It must list every default family, listed in the sentence below the table; a family may be added and never removed. `kinds` is a non-empty list, `schema_dir` a repository-relative path (no `..`, no absolute path) and `date` a `YYYY-MM-DD` resolution date. |
| `quality.conditional_gates` | Optional list that contains `G7-host`, `R5`, `R5-cluster`, `R6`, `R7` and `DE`. A gate may be added and never removed. |
| `quality.max_qa_minutes` | Optional positive integer, at most `150`. A higher value is looser. |
| `scale.quick_max_lines` | A non-negative integer, at most `200`. |
| `scale.enterprise_min_services` | A non-negative integer, at most `3`. |
| `scale.service_roots`, `migration_globs`, `hosting_globs`, `protected_globs`, `shared_globs` | Optional lists of non-empty strings. |

The twelve default CRD families are `rollouts`, `gateway-api`, `servicemonitor`, `prometheusrule`, `clusterimagepolicy`, `cloudnativepg`, `sealedsecret`, `argo-cd`, `cert-manager`, `system-upgrade-controller`, `victoria-metrics-operator` and `perses`.

## Rollout, bootstrap, hosting scope and wait

Every key of this section is optional. A missing `rollout` key takes the shipped default, and the values below are the loosest allowed.

| Key | Rule |
| --- | --- |
| `rollout.soak_seconds`, `rollout.min_requests` | Integers, at least `1800` and `5000`. A lower value is looser. |
| `rollout.max_error_ratio`, `rollout.max_p95_seconds` | Non-negative numbers, at most `0.001` and `0.3`. A higher value is looser. |
| `rollout.business_guardrails` | A list, empty by default. Each entry holds exactly `name` (non-empty, unique), `query` (PromQL containing both `{service}` and `{env}`), `comparator` (`min` or `max`) and `threshold` (a number). Every defect is `VIOLATION: rollout.business_guardrails`. A protected-config entry that only a maintainer changes. |
| `wait.interval_seconds`, `wait.polls` | Integers from 60 to 600 and from 1 to 6. |
| `platform_repo`, `org_app` | `platform_repo` is `owner/name` and needs `org_app`, a non-empty string. |
| `flags.files` | `test` and `prod`, each a repository-relative path. `capabilities.flags: true` needs both. |
| `capabilities` | A mapping whose values are `true` or `false`. |
| `versions_unverified` | A list of tool names the pin tool could not resolve, without repeats. Written by the pin tool. |
| `images.local_registry_pattern` | Starts with `k3d-`, `localhost` or `*.localhost`, and its host is a local registry; any other registry, GHCR included, is refused. |
| `hosting_scope.preview_artifact` | With `pulumi` in `engines`, a bare name matching `^[A-Za-z0-9._-]+$` without `..`. |
| `hosting_scope.extra_allow` | A list of `{prefix, approved_by, approval_ref}`. The prefix is a resource-type prefix such as `digitalocean:` with no wildcard. A protected-config entry that only a maintainer adds. Only `hosting_scope.py check` honours it; the generated conftest policy covers the allowlist alone. |
| `bootstrap` | `null`, or the R3 waiver of ADR-31 described below. |

A `bootstrap` entry holds `waive`, `repositories`, `until`, `approved_by` and `approval_ref`, and optionally `contract_version_ceiling` (a positive integer).

- It exits 0 only when `waive` is exactly `[R3]`, `repositories` lists the current repository (`project.repo`), `until` is a date that is today or later, both approval fields are non-empty, `make.stack_test` is `null` and the platform contract, when it can be read, does not say the stack is available.
- It exits 1 when the contract says `stack.status: available`, or when the contract version is above `contract_version_ceiling`. A contract that is missing or unreadable under `--repo` is not a finding of this validator; the result-record validator reads its own `--contract`.
- The contract is read under the `--repo` directory (default `.`). `validate(profile, repo, today)` takes the same two values for tests.
- `bootstrap` is a protected-config entry that only a maintainer sets.

## Components, drills, cost and runner

Every key of this section is optional. A violation names the key.

| Key | Rule |
| --- | --- |
| `components.phase` | One of `P0`, `P1`, `P2`, `P3`, `P4`. |
| `components.decisions` | A list of repository-relative paths; a path with `..` or an absolute path is refused. A record counts for a spike only when its file name starts with the spike id (`E26-relay.md` for `E26`) and it holds a `Status: accepted` line. |
| `components.org_ids_file` | A repository-relative path; a path outside the repository is refused. |
| `components.non_component_globs` | A list of repository-relative globs that compile; an empty glob and an unbalanced bracket or opening brace are refused; a `]` right after `[` or `[!` is a literal, as in fnmatch. |
| `drills.<name>` | `<name>` is `pitr-restore`, `node-loss`, `etcd-restore`, `state-export-restore`, `destroy-and-recreate` or `full-rebuild`. The entry holds `components` (a non-empty list of catalog ids `C-01` to `C-37`) and `records` (a non-empty list). A drill may hold several records, such as the manual `P1` and weekly `P3` records of `pitr-restore`. |
| `drills.<name>.records[]` | Exactly `artifact` (a bare name matching `^[A-Za-z0-9._-]+$`), `max_age_days` (a positive integer that may only tighten the org plan floor; a `pitr-restore` record required from `P3` is at most 7) and `required_from` (a phase). |
| `cost.cap_usd_incl_vat` | A positive number, at most `125`. |
| `cost.vat_percent` | A number from 20 to 100; a value under 20 loosens the cap (ADR-55). |
| `cost.scenario` | Exactly `worst`; a displayed-price scenario is refused. |
| `cost.price_table` | Exactly `server_price_eur`, `second_region_fee_eur` and `usd_per_eur`, each a positive number or a non-empty list of positive numbers, except that `second_region_fee_eur` may be zero; the cost check prices at the highest. |
| `runner.vcpu`, `runner.memory_gb` | Positive finite numbers. |

When a `drills` block is present it must hold `pitr-restore`, and that drill needs at least one record with `max_age_days` of 7 or less.

## Companions, best practices and MCP servers

All three blocks are optional and start nothing: a profile that lists no companion and no MCP server passes unchanged and `schema_version` stays 2. A violation names the entry and the key and never repeats a value that looks like a credential.

| Key | Rule |
| --- | --- |
| `companions` | A list of pinned companion plugins with unique names; an empty list is valid. How a companion is pinned, refreshed and reviewed is in [companions.md](companions.md). |
| `companions[]` | Exactly `name`, `source` (an HTTPS repository URL without credentials), `commit` (a full 40-hex commit; a tag, a branch or a short hash is refused), `tree_sha256` (64 hex), `licence`, `skills_allow` (a non-empty list of skill names), `tier`, `reviewed_on` (a date) and `reviewed_by`; `licence_reason` is the only optional key. |
| `companions[].tier` | Only `T0` (Markdown only); `T1` and `T2` are refused. |
| `companions[].licence` | `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause` or `ISC`; `MPL-2.0` and `CC-BY-4.0` pass only with a written `licence_reason`; any other licence is refused. |
| `companions[].hooks`, `companions[].mcp`, `companions[].bin` | `hooks`, `mcp` and `bin` are refused whatever their value: a companion carries no executable content. |
| `best_practices.catalog` | Must equal `contract/best-practices.yml`. |
| `best_practices.min_blocking_severity` | `blocking`, `major` or `advisory`. |
| `best_practices.waivers` | Must be the empty list; no waiver exists, so a non-empty list is refused. |
| `mcp.servers` | A list of declarations; an empty list is valid and starts nothing. |
| `mcp.servers[].id` | `argocd`, `kubernetes` or `cloudflare`; any other id is refused. |
| `mcp.servers[].context` | A non-empty subset of `local`, `rehearsal`, `main` and `cloudflare-account`. |
| `mcp.servers[].credential_env` | A list of variable names matching `^[A-Z][A-Z0-9_]*$`; the name of a variable, never its value. |
| `mcp.servers[].credential_path` | Only `proxy`. `launcher` is refused as deferred and a path to a credential file is refused. |
| `mcp.servers[].endpoint` | Optional; a map from a declared context to the base URL of that target, with no credentials, query, fragment, `$`, `{` or `}`, and a port of 1 to 65535. |
| `mcp.servers[].endpoint` (scheme) | A shared target needs `https`; the `local` URL may use `http`. |
| `mcp.servers[].endpoint` (local host) | The `local` URL names a local host only: `host.docker.internal` or a name ending in `.test`. When the endpoint is required, the profile validator refuses `localhost`, a loopback address and a `.localhost` name for `local`; `mcp_guard.py` refuses them again at launch, because the instance runs in a container. |
| `mcp.servers[].endpoint` (required) | A server whose contract entry has `endpoint_env` (Argo CD: `ARGOCD_BASE_URL`) needs one URL for every declared context; the profile validator and `mcp_guard.py config` both refuse a profile that lacks one, and each URL passes the same rule again at launch. |
| `mcp.servers[].endpoint` (kubeconfig) | A server whose contract entry has `kubeconfig_file` (Kubernetes) needs one URL for each shared context (`rehearsal`, `main`); `mcp_guard.py config` writes it into the generated kubeconfig of that instance, next to the token placeholder, and prints the file texts under `files`. The `local` instance mounts the isolated k3d kubeconfig and needs none. |
| Read-only config file | A shared instance of a server whose contract entry has `readonly_toml` and `config_flag` (Kubernetes) mounts the directory `target/do-sdlc/mcp/<instance>` read-only at `/etc/mcp` and starts with `--config /etc/mcp/config.toml`, which holds `read_only = true`; the server has no runtime flag for it. The setup step writes the files that `config` prints. |
| Credential placeholder | Every instance of a server whose contract entry has `credential_placeholder_env` (Argo CD: `ARGOCD_API_TOKEN`) gets `-e NAME=held-by-network-proxy`, shared instances included, because the server refuses a call without a token. |
| Credential holder | The network proxy holds the real token of each target (a read-only project role for rehearsal and main, a local k3d account for `-local`) and replaces the placeholder on the wire; no agent variable carries a value and `mcp_guard.py verify` does not read it. |
| Container egress | The launch passes no proxy variable and no CA mount: the container reaches the network proxy through the proxy settings of the container runtime (the docker client proxy configuration and CA bundle) or a transparent proxy of the host. |
| Cluster CA | The generated kubeconfig of a shared instance holds the server URL and the token placeholder and no `certificate-authority` entry; see the notes below the table. |
| Local default config | The `-local` launch of a server with `default_config_env` sets that variable empty, so the server uses its built-in stdio defaults; see the notes below the table. |
| Manifest argument | The guard reads the `resource` argument (the manifest of `resources_create_or_update`) by its `kind` fields, not by substring, so `secretKeyRef` and `imagePullSecrets` in a Deployment are allowed and a manifest of the kind `Secret` is denied. A value with no `kind` field keeps the substring rule. |
| `mcp.servers[].pin` | Optional; a non-empty pin reference for the server image. |
| any `mcp` key | A string that has the shape of a token (a cloud access key, a source-host token, a JWT, a bearer value or a prefixed API key) is refused. |

Notes on the table:

- Cluster CA: the launch mounts no CA. A k3s API server presents a certificate of its private cluster CA, so the shared call works only when the network proxy terminates TLS with a CA that the container runtime trusts (the same CA bundle as the egress row), or when the endpoint is served with a publicly trusted certificate.
  The setup step (Story 5.9, with Story 8.34) must say which of the two applies to each shared target; a per-target CA path is not generated.
- Local default config: a server whose contract entry has `default_config_env` (Kubernetes: `MCP_CONFIG_PATH`) names a default config file in its image, and that file sets a port, so the server would serve HTTP and not stdio.
  The `-local` launch passes no `--config`, so it sets that variable empty with `-e NAME=` and the server uses its built-in defaults (stdio). Shared instances pass `--config` and are not affected.

## Contexts and engines

- Each of `contexts.local`, `contexts.main` and `contexts.rehearsal` is a list. An entry is a context name or a mapping `{name, writable}`.
- A `main` or `rehearsal` entry marked writable is a violation, because test and prod are namespaces of the main cluster and agents never write to it.
- A context name that appears in two lists is a violation.
- Any other key under `contexts` is an unknown key.
- `engines` accepts only `pulumi`; any other engine name is a violation.

## Models

Sessions that scripts and commands launch are routed by pattern. A value that does not match is `VIOLATION: models.<key>`.

| Key | Pattern |
| --- | --- |
| `models.review` | `^claude-opus-` |
| `models.judge` | `^claude-opus-` |
| `models.plan` | `^claude-sonnet-` |
| `models.implement` | `^claude-sonnet-` |

## Versions

Each `versions` entry is a mapping named after the tool, with `version`, `date` and optional `source`.

- `version` is a quoted exact version such as `"4.0.0"`, with an optional leading `v` and an optional pre-release suffix. `latest`, `*`, `^`, `~`, `>=` and other ranges are refused.
- `date` is the date of the version in `YYYY-MM-DD` form, the release date of the pinned version when it is known, else the day it was resolved; a missing or invalid date is `VIOLATION: versions.<name>.date`.
  The 14-day rule of `pin_versions.py` measures this date (an entry `date` in the registry, else the registry `date`); it cannot see a release date elsewhere, so a version released earlier than it was resolved carries its release date here, and the rule measures the age that FR-45 names ("the adopted version is at least 14 days old").
- The versions block is written by the pin tool, not by hand.

`scripts/pin_versions.py` pins the tools the profile names: `argo_cd`, `argo_rollouts`, `argo_rollouts_gateway_api_plugin`, `helm`,
  `tilt`, `k3d`, `policy_controller`, `cosign`, `trivy`, `kubeconform`, `kube_linter`, `victoriametrics`, `victorialogs`, `vector`, `cert_manager`, `sealed_secrets`, `go_feature_flag`, `cloudnativepg`, `pulumi`, `kubernetes`, `system_upgrade_controller`, `cloudflared`, `valkey`, `kafka` and `seaweedfs` (the local S3 store).
  The relay choice is a decision record, not a version: the registry lists it under `records` as `{"relay_choice": {"path": "<repository path>"}}` and the script prints `RECORD: relay_choice=<path>` without writing a pin.

```text
python3 -I scripts/pin_versions.py --profile .claude/devops-sdlc.yml --registry registry.json --change-date 2026-12-12 --root .
```

- The registry is a JSON object `{"date": "YYYY-MM-DD", "tools": {<name>: {"version", "source", "date", "verified"}}}`. An entry date overrides the registry date. An entry with `"verified": false` is written with the source `unverified`.
  A tool the registry does not mention is not written, an earlier entry of it is kept, the line `UNVERIFIED: <name>` is printed and the name is recorded in the optional top-level list `versions_unverified`, which the next run recomputes and removes when empty.
- The date comes from the registry, never from the clock, and the profile is written with the shared YAML writer after validation, so a second run on the same input leaves identical bytes.
- A registry URL is read only with `--allow-network` (https, or http on a loopback host). Without the flag the script exits 2 and opens no connection.
- With `--change-date YYYY-MM-DD` the 14-day rule runs: a candidate resolved less than 14 days before the change date is refused (`REFUSED: <name> <version>: resolved <date>, <n> days before <change date>, minimum 14`); a pin dated 14 days before passes.
  The flag is required whenever the registry holds a candidate pin: without it the script exits 2 and writes nothing, so the rule cannot be skipped.
- With `--root DIR` each `records` path must be a file below DIR that holds a `Status: accepted` line, otherwise the run is refused. Without it the script prints `NOT CHECKED: record <name> (no --root)`.
- A candidate that names an `oci://` `chart` needs a `digest` (`sha256:` and 64 hex characters) or `"presync_digest_check": true`; otherwise it is refused. The digest itself lives in `platform/versions.yaml`, not in the profile.
- Exit 0 pinned. Exit 1 a finding: a malformed registry, a refused candidate, or a floating range or `latest` that the validator rejects (nothing is written). Exit 2 a usage error, an unknown name (named in the message), an unreadable input or a refused network read.

## Migrating a version 1 profile

`scripts/migrate_profile.py` converts the 0.1.0 JSON profile without dropping a value silently.

```text
python3 -I scripts/migrate_profile.py --json .claude/devops-sdlc.json --out .claude/devops-sdlc.yml
```

- `targets[].stack_type` becomes `kind`; the `id` and `root` are kept. A target of the removed `terraform` or `terraspace` engine is not migrated.
- A command `["make", X]` becomes the value of the existing `make.*` key of the stage it served, only when X is a bare target name:
  the `validate` stage of a pulumi target maps to `make.pulumi_validate`, and the `test` stage maps to `make.stack_test` only when the command is an end-to-end test (the target name says `e2e` or `end-to-end`).
  A unit-test command is not mapped. The `check`, `security` and `preview` stages have no matching key.
- Every command that is not mapped, every credentialed preview command, every dropped target and every environment entry (`stack`, `account_id`, `region`, `backend`) is printed as one `degrade_notes: <text>` line on standard output,
  passed through the redaction filter first, so a token or a key inside an old argument vector is masked and the masked value still counts as listed. Nothing is copied into the profile unless it is a bare make target.
- The keys the version 1 profile never had start from the shipped defaults. The result is checked with the validator before it is written, so the file always passes `validate_profile.py`, and a second run on the same input writes the same bytes.
- Exit 0 prints the notes and `MIGRATED: <file>`. Exit 1 means nothing can be migrated, for example when no pulumi target remains; no file is written. Exit 2 is a usage error or an input that is not a version 1 profile.

## Example

```yaml # profile-example
schema_version: 2
project:
  name: acme-platform
  repo: acme/platform
targets:
  - id: charts
    kind: helm
    root: charts
make:
  helm_lint: helm-lint
  contract_lint: null
models:
  review: claude-opus-5-5
  judge: claude-opus-5-5
  plan: claude-sonnet-5-5
  implement: claude-sonnet-5-5
versions:
  helm: {version: "4.0.0", date: "2026-12-01", source: registry}
```

The example is abridged; the full valid profile is `tests/fixtures/profiles/valid.yml`.
