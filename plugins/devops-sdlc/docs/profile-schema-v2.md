# DevOps SDLC repository profile, version 2

The version 2 profile is the YAML file `.claude/devops-sdlc.yml`. It is read by `scripts/validate_profile.py`, which prints `VALID` and exits 0, or prints one `VIOLATION: <key>: <reason>` line for each finding and exits 1. Other scripts call `load_profile()` from the same module, which returns the parsed profile or raises `ProfileError` with the findings.

This document is the version 2 schema. The version 1 JSON profile is still described by `docs/profile-schema.md`, which the unchanged setup command links until the cutover, when this document replaces it.

```text
python3 -I scripts/validate_profile.py [--profile FILE] [--repo DIR]
```

Without `--profile` the file is `<repo>/.claude/devops-sdlc.yml`. A file that is missing, unreadable or outside the YAML subset of `scripts/miniyaml.py` is reported as `VIOLATION: profile: cannot read: <reason>`.

## Top-level keys

Every key below is allowed, any other key is a violation named after the key. The required keys must be present.

| Key | Required | Rule enforced by this version |
| --- | --- | --- |
| `schema_version` | yes | The integer `2`. |
| `project` | yes | Exactly `name` (non-empty, at most 160 characters) and `repo` (`owner/name`). |
| `targets` | yes | 1 to 100 mappings with `id`, `kind` and `root`. |
| `make` | yes | Every make key listed below, each a bare target name or `null`. |
| `quality` | yes | Tighten-only gate values. |
| `scale` | yes | Tighten-only thresholds and glob lists. |
| `platform_contract` | yes | A repository-relative path. |
| `contexts` | yes | The lists `local`, `main` and `rehearsal`. |
| `engines` | yes | A list that holds only `pulumi`. |
| `models` | yes | The four model-routing keys. |
| `versions` | yes | Exact versions with a resolution date; may be empty. |
| `platform_repo`, `org_app`, `observability`, `flags`, `images`, `rollout`, `wait`, `hosting_scope`, `verification`, `bootstrap`, `capabilities` | no | Known keys. Their value rules follow in the rollout, bootstrap, hosting scope and wait story of the plan; until then they are accepted as written. |

## Targets

| Field | Rule |
| --- | --- |
| `id` | 1 to 80 letters, digits, dots, underscores or hyphens, starting alphanumeric, unique in the list. A duplicate is `VIOLATION: targets[N].id`. |
| `kind` | One of `helm`, `kustomize`, `tilt`, `k3d`, `platform`, `pulumi`, `policy`. |
| `root` | A repository-relative path; `.` is allowed. No absolute path, `~` prefix, backslash or `..` component. |

## Make targets

The `make` mapping holds exactly these keys: `helm_lint`, `helm_template`, `kubeconform`, `kube_linter`, `policy_test`, `trivy_config`, `trivy_image`, `trivy_fs`, `promtool`, `conftest`, `contract_lint`, `k3d_up`, `deploy_local`, `rollout_dryrun`, `shadow_e2e`, `stack_up`, `stack_test`, `stack_logs`, `stack_down`, `k3d_down`, `ci_list` and `pulumi_validate`.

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
| `scale.quick_max_lines` | A non-negative integer, at most `200`. |
| `scale.enterprise_min_services` | A non-negative integer, at most `3`. |
| `scale.service_roots`, `migration_globs`, `hosting_globs`, `protected_globs`, `shared_globs` | Optional lists of non-empty strings. |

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
- `date` is the resolution date in `YYYY-MM-DD` form; a missing or invalid date is `VIOLATION: versions.<name>.date`.
- The versions block is written by the pin tool, not by hand.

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
