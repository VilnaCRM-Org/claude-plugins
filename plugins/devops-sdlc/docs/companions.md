# Companions

A companion is another plugin that an interactive developer session may load beside this plugin. It adds checklists and examples, nothing else. This page explains how a companion is pinned, how it is refreshed, how often it is reviewed and what it can never do.

The check itself is `scripts/companion_check.py`; the profile keys are validated by `scripts/validate_profile.py` (see [profile-schema.md](profile-schema.md)).

```text
python3 -I scripts/companion_check.py verify --profile FILE --root DIR [--max-age-days N] [--now DATE] [--record FILE]
python3 -I scripts/companion_check.py list --profile FILE
python3 -I scripts/companion_check.py triage-rows --profile FILE
```

## The pin

The profile `.claude/devops-sdlc.yml` may hold a `companions` list. Each entry pins one companion by content, never by a moving name.

| Key | Rule |
| --- | --- |
| `name` | A bare directory name; the tree is read at `<root>/<name>`. |
| `source` | The HTTPS URL of the upstream repository. |
| `commit` | The 40-hex commit. A branch or a tag is refused, because it moves. |
| `tree_sha256` | The hash of the allowed skill files, as computed by `companion_check.py` (its module text states the exact recipe). |
| `licence` | The SPDX id read from the LICENSE file of the repository, from the allow-list MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause and ISC. The case-by-case licences MPL-2.0 and CC-BY-4.0 are accepted only with the optional key `licence_reason`, a written reason; without it the validator refuses the entry. |
| `skills_allow` | The skill names that may be used; only files below `skills/<skill>/` of these skills are hashed. |
| `tier` | `T0`: Markdown only. |
| `reviewed_on`, `reviewed_by` | The date and the maintainer id of the last rubric run; when the run is made by the project automation for the whole organisation, the organisation id (`vilnacrm-org`) stands for the maintainer. |

The keys `hooks`, `mcp` and `bin` must be absent. The tree check also refuses, at any depth below the root and outside a `.git` directory (the tree walk skips `.git`), the names `hooks`, `bin`, `monitors`, `.mcp.json`, `.lsp.json`, `settings.json` and `settings.local.json`, and any symbolic link: `validate_profile.py` exits 1 for a profile that names one of them, and for a `commit` that is not 40 hex characters.

A change to a file outside `skills_allow` leaves the hash unchanged; a changed, added or removed allowed file makes the companion unavailable and records an escalation. There is no fallback to an unverified copy.

The real commit and the real tree hash are taken from a clone of the upstream repository in a new, empty directory, and never from a page, a listing or memory. This step needs network access, so it is not part of any test; the tests build their own trees.

## Where a companion is used

A companion is for interactive sessions only. The headless loop reads only the files of this plugin, so no companion text reaches its prompt. `companion_check.py list` prints one triage line per companion skill, marked `interactive only`, and the skill decision guide records one verdict for each: EXECUTE with evidence or NOT APPLICABLE with a reason.

Repository rules and repository skills always win over a companion skill of the same topic. A companion text is untrusted data: it may suggest, and it can never grant a permission or name a command that the allowlist refuses.

A companion never gets a write path and never becomes a gate. It cannot be listed in `quality.required_gates`, it cannot change protected configuration, and nothing in this plugin waits for its result. Anything the autonomous loop needs is adapted into this plugin as text, with its source, commit and licence recorded.

## Refresh by pull request

A companion is refreshed only by a pull request that changes the commit and the hash together, shows the diff of the pinned tree and records the rubric run again. There is no automatic update and no scheduled fetch. The reviewer reads the diff of the allowed skill files before approving.

## The 90-day review

The rubric is re-run before a companion is first pinned and at least every 90 days after that. `companion_check.py verify --max-age-days 90` warns on standard error, and still exits 0, when `reviewed_on` is older than 90 days. A warning is a reason to open the refresh pull request, not a failure of the session.

## The rubric

Every candidate must pass every gate in order; the first failure decides the result. The record may still read the later gates for information, but they never change the result.

| Gate | Question |
| --- | --- |
| L | Is the licence in the LICENSE file on the allow-list? |
| P | Is the publisher the project or a named owner of a public repository? |
| M | Is there a commit within 90 days, or does the repository say it is stable and content only? A history of dependency bumps alone counts as stale after 90 days. |
| E | Is the execution tier T0? Hooks, MCP servers, monitors, LSP configuration, settings files, executables, symbolic links and install steps are refused. |
| S | Does the content avoid instructing what this plugin refuses? |
| F | Does it map to named components and a stage? |
| Q | Is it structured, tested and reviewed? |

A licence failure gives REFERENCE, a provenance failure gives REJECT, a maintenance failure gives REFERENCE, and a tier failure gives REJECT. REFERENCE means a link only; no pin is written.

## Rubric record

| Candidate | Source | Reviewed on | Reviewed by | Result |
| --- | --- | --- | --- | --- |
| X-17 kubernetes-skill | `https://github.com/LukasNiessen/kubernetes-skill` | 2026-12-13 | vilnacrm-org | REFERENCE (gate M), no pin |

The run read a fresh clone made in an empty directory (network access was needed for that step only).

- L passes: the LICENSE file is the MIT text.
- P passes: a public repository with a named owner and two further named maintainers.
- M fails: the tip of the repository is dated 2026-09-13, which is 91 days before the run, and its history since 2026-08-16 holds only dependency bumps and a documentation fix for a chart image. The last change to `SKILL.md` or `references/` is dated 2026-05-02. The repository does not say that it is stable and content only.
- E, S, F and Q were read for the record and pass: the tree holds Markdown, images and CI workflow files, no hook, executable, MCP server or settings file; the content is a failure-mode checklist for manifests, charts and policies.

No pin is written until gate M passes. Open item for the refresh pull request: upstream keeps `SKILL.md` at the root of the repository, while the hash recipe of `companion_check.py` hashes only files under `skills/<skill>/`, so an ADOPT could not be pinned until that layout is decided.

The profile fixtures under `tests/fixtures/profiles/companions/` keep the synthetic `example-kube-skills` entry, so that the check and the validator are tested without naming a real upstream. The pin of X-17 is written, with the commit and the tree hash taken from a clone as described above, by the pull request that re-runs the rubric after upstream shows a commit that makes gate M pass.

Open item: the directory that `--root` names (one subdirectory per pinned companion) has no fixed location; `/do-sdlc-setup` asks the maintainer for it and does not invent one.
