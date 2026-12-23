# Release Process

Versioning, tagging, and marketplace pinning for php-backend-sdlc
(ADR-9, architecture §6).

## Versioning (semver)

Every release bumps `version` in `.claude-plugin/plugin.json`:

- **MAJOR** — profile `schema_version` bump or a command-contract
  break (renamed/removed commands, changed stage exit conditions).
- **MINOR** — a new skill, command, or [profile key](profile-schema.md).
- **PATCH** — fixes with no contract change.

## Tags

Tag format: `php-backend-sdlc-vX.Y.Z` (one plugin per tag namespace in
this marketplace repo). On tag builds, the `manifest-validate` CI job
asserts the tag version equals `plugin.json`'s `version` — a mismatch
fails the release. On tag builds the `eval-record` job also
requires a full, current trigger pass
(`check_record.py --release php-backend-sdlc`). php-backend-sdlc has trigger
cases, so this check fails until a full, current trigger pass of all of them is
recorded.

## Marketplace source and the pin trigger

v1 ships with a relative source in `.claude-plugin/marketplace.json`
(`"source": "./plugins/php-backend-sdlc"`): installers track `main`.

**Pin trigger:** at the FIRST external consumer or v1.0.0 — whichever
comes first — the marketplace entry switches to a pinned `git-subdir`
source:

```json
{
  "source": "git-subdir",
  "url": "https://github.com/VilnaCRM-Org/claude-plugins",
  "path": "plugins/php-backend-sdlc",
  "ref": "php-backend-sdlc-vX.Y.Z",
  "sha": "<commit pin>"
}
```

From then on installs are reproducible per release and `main` can move
freely between tags.

## Release checklist

1. All `ci.yml` jobs green on the release PR, `eval-record` included.
   Before tagging, `python3 tools/plugin-evals/check_record.py --release
   php-backend-sdlc` passes on the commit to be tagged.
2. `plugin.json` version bumped per the semver rules above.
3. Changelog entry appended below.
4. Tag `php-backend-sdlc-vX.Y.Z` pushed; the tag build's
   `manifest-validate` (version match) and `eval-record` jobs must pass.
5. Past the pin trigger: marketplace `ref`/`sha` updated to the new
   tag.

## Changelog

### 0.2.0

- Review gate: a required, blocking prerequisite of `/sdlc-finish-pr`
  and `/sdlc`. Six isolated reviewers (FR/NFR, code, security,
  performance, architecture, QA/ops) must pass on the head commit before
  a PR is marked ready or a run reports SUCCESS. Adds the `review-gate`
  skill, six `gate-*-reviewer` agents and the `/sdlc-review-gate`
  command; the managed governance block now names the gate.

### 0.1.0

- Initial plugin: 8 SDLC commands, setup/review/PR scripts with bats
  coverage, canonical profile schema, repo CI with seven validation
  jobs.
