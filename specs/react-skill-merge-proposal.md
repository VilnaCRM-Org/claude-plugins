# React plugin: skill merge proposal

A proposal only: nothing under `plugins/` is changed on this branch.

## Result

- Skills: 87 to 52 (22 merges).
- Skill list (model listing, React alone): 28,628 to about 20,323 characters.
- That meets the target of about 20,000 characters.

Sizes are the listing entry (name and description) computed from the draft descriptions, not a new
capture. Merging should go further only where skills really overlap.

## How nothing gets lost

- Each old body moves unchanged to `references/<old-name>.md` under the new skill.
- The new `SKILL.md` is a short router that says which reference answers which symptom, and keeps the
  "never" rules of every old skill in itself, so they apply without opening a reference.
- Every case moves to the new name with its prompt and grader otherwise unchanged; none is dropped.

## What needs the owner's approval first

- Moving cases edits graders (the expected skill name) and tags under `evals/`.
- Commands, agents, docs, tests and the review case that expects a verdict for every skill name the old
  skills and their count, so they change in the same pull request.
- A merged description covers more ground and may trigger less reliably. That only a paid run shows.

## Sizes

| New name | Old skills | Before | After | Saved |
| --- | --- | --- | --- | --- |
| `storybook-story-authoring` | 3 | 609 | 211 | 398 |
| `visual-baselines` | 2 | 434 | 188 | 246 |
| `figma-design` | 3 | 621 | 180 | 441 |
| `dev-container-troubleshooting` | 3 | 619 | 207 | 412 |
| `mutation-barrel-imports` | 2 | 452 | 183 | 269 |
| `mutation-ci-time` | 2 | 409 | 193 | 216 |
| `mutation-testing-stryker-gotchas` | 2 | 417 | 213 | 204 |
| `accessible-name-assertions` | 2 | 424 | 197 | 227 |
| `qlty-troubleshooting` | 3 | 567 | 179 | 388 |
| `ci-failure-diagnosis` | 3 | 683 | 195 | 488 |
| `ci-execution-changes` | 2 | 478 | 199 | 279 |
| `github-actions-checks` | 2 | 411 | 181 | 230 |
| `code-review` | 2 | 529 | 174 | 355 |
| `pr-merge-readiness` | 3 | 708 | 200 | 508 |
| `documentation` | 2 | 411 | 160 | 251 |
| `gate-authoring` | 6 | 1380 | 195 | 1185 |
| `bats-test-workflow` | 2 | 463 | 146 | 317 |
| `test-hygiene` | 3 | 565 | 179 | 386 |
| `frontend-quality-workflow` | 3 | 670 | 207 | 463 |
| `library-public-api` | 2 | 495 | 168 | 327 |
| `frontend-performance` | 3 | 689 | 202 | 487 |
| `complexity-management` | 2 | 422 | 194 | 228 |
| Total | 57 | 12456 | 4151 | 8305 |

## Merges

### `storybook-story-authoring`

Old: `storybook-story-authoring`, `storybook-controlled-components`, `storybook-visual-state-nested-props` (355 body lines together).

Draft description: Use when adding or changing a story, when a controlled input is frozen in Storybook, or when a screenshot test sets story state with &args= and it never applies.

Cases that move to it:

- `trigger/storybook-story-authoring--heldout` (from `storybook-story-authoring`)
- `trigger/storybook-story-authoring--tune` (from `storybook-story-authoring`)
- `trigger/storybook-controlled-components--heldout` (from `storybook-controlled-components`)
- `trigger/storybook-controlled-components--tune` (from `storybook-controlled-components`)
- `trigger/storybook-visual-state-nested-props--heldout` (from `storybook-visual-state-nested-props`)
- `trigger/storybook-visual-state-nested-props--tune` (from `storybook-visual-state-nested-props`)

### `visual-baselines`

Old: `playwright-visual-baseline-grep-title`, `storybook-dev-server-visual-test-staleness` (195 body lines together).

Draft description: Use when regenerating visual baselines: a --grep run writes no PNG, screenshot tests stay green on an old render, or diff tolerance is in question.

Cases that move to it:

- `trigger/playwright-visual-baseline-grep-title--heldout` (from `playwright-visual-baseline-grep-title`)
- `trigger/playwright-visual-baseline-grep-title--tune` (from `playwright-visual-baseline-grep-title`)
- `trigger/storybook-dev-server-visual-test-staleness--heldout` (from `storybook-dev-server-visual-test-staleness`)
- `trigger/storybook-dev-server-visual-test-staleness--tune` (from `storybook-dev-server-visual-test-staleness`)

### `figma-design`

Old: `figma-design-check`, `figma-design-review-before-code`, `storybook-figma-audit` (294 body lines together).

Draft description: Use when UI work has a Figma design: review a node before coding, compare code with it through Figma MCP, or sweep a component suite for drift.

Cases that move to it:

- `trigger/figma-design-check--heldout` (from `figma-design-check`)
- `trigger/figma-design-check--tune` (from `figma-design-check`)
- `trigger/figma-design-review-before-code--heldout` (from `figma-design-review-before-code`)
- `trigger/figma-design-review-before-code--tune` (from `figma-design-review-before-code`)
- `trigger/storybook-figma-audit--heldout` (from `storybook-figma-audit`)
- `trigger/storybook-figma-audit--tune` (from `storybook-figma-audit`)

### `dev-container-troubleshooting`

Old: `storybook-dev-host-launch`, `rsbuild-dev-server-containerized-ci`, `docker-dev-rebuild-after-migration` (299 body lines together).

Draft description: Use when a containerized dev server or Storybook hangs or is unreachable, or the container acts stale after a Dockerfile, Node or package manager change.

Cases that move to it:

- `trigger/storybook-dev-host-launch--heldout` (from `storybook-dev-host-launch`)
- `trigger/storybook-dev-host-launch--tune` (from `storybook-dev-host-launch`)
- `trigger/rsbuild-dev-server-containerized-ci--heldout` (from `rsbuild-dev-server-containerized-ci`)
- `trigger/rsbuild-dev-server-containerized-ci--tune` (from `rsbuild-dev-server-containerized-ci`)
- `trigger/docker-dev-rebuild-after-migration--heldout` (from `docker-dev-rebuild-after-migration`)
- `trigger/docker-dev-rebuild-after-migration--tune` (from `docker-dev-rebuild-after-migration`)

### `mutation-barrel-imports`

Old: `mutation-test-barrel-import-trap`, `mutation-gate-barrel-leaf-extraction` (217 body lines together).

Draft description: Use when mutation testing is slow or times out because a barrel import drags unrelated or whole component suites into every mutant run.

Cases that move to it:

- `trigger/mutation-test-barrel-import-trap--heldout` (from `mutation-test-barrel-import-trap`)
- `trigger/mutation-test-barrel-import-trap--tune` (from `mutation-test-barrel-import-trap`)
- `trigger/mutation-gate-barrel-leaf-extraction--heldout` (from `mutation-gate-barrel-leaf-extraction`)
- `trigger/mutation-gate-barrel-leaf-extraction--tune` (from `mutation-gate-barrel-leaf-extraction`)

### `mutation-ci-time`

Old: `mutation-shard-capacity-growth`, `stryker-mutation-timeout-regression-alarm` (191 body lines together).

Draft description: Use when a mutation job nears the CI timeout, has none, takes far longer, reports Timeout, shards unevenly, or someone proposes raising timeout-minutes.

Cases that move to it:

- `outcome/outcome-slow-shard-cap` (from `mutation-shard-capacity-growth`)
- `trigger/mutation-shard-capacity-growth--heldout` (from `mutation-shard-capacity-growth`)
- `trigger/mutation-shard-capacity-growth--tune` (from `mutation-shard-capacity-growth`)
- `trigger/stryker-mutation-timeout-regression-alarm--heldout` (from `stryker-mutation-timeout-regression-alarm`)
- `trigger/stryker-mutation-timeout-regression-alarm--tune` (from `stryker-mutation-timeout-regression-alarm`)

### `mutation-testing-stryker-gotchas`

Old: `mutation-testing-stryker-gotchas`, `jsdom-mui-mutation-traps` (189 body lines together).

Draft description: Use when a Stryker result makes no sense: no tests run, disable comment ignored, merged score below every shard, flaky survivors, or MUI survivors in jsdom.

Cases that move to it:

- `outcome/outcome-mutant-survives-tests-zero` (from `mutation-testing-stryker-gotchas`)
- `trigger/mutation-testing-stryker-gotchas--heldout` (from `mutation-testing-stryker-gotchas`)
- `trigger/mutation-testing-stryker-gotchas--tune` (from `mutation-testing-stryker-gotchas`)
- `trigger/jsdom-mui-mutation-traps--heldout` (from `jsdom-mui-mutation-traps`)
- `trigger/jsdom-mui-mutation-traps--tune` (from `jsdom-mui-mutation-traps`)

### `accessible-name-assertions`

Old: `aria-label-split-text-rendering`, `jest-dom-aria-assertion-pattern` (199 body lines together).

Draft description: Use when getByRole cannot find split or styled text, or ARIA and form-state assertions are rejected by jest-dom lint rules or leave mutants alive.

Cases that move to it:

- `trigger/aria-label-split-text-rendering--heldout` (from `aria-label-split-text-rendering`)
- `trigger/aria-label-split-text-rendering--tune` (from `aria-label-split-text-rendering`)
- `trigger/jest-dom-aria-assertion-pattern--heldout` (from `jest-dom-aria-assertion-pattern`)
- `trigger/jest-dom-aria-assertion-pattern--tune` (from `jest-dom-aria-assertion-pattern`)

### `qlty-troubleshooting`

Old: `qlty-transient-build-error`, `qlty-eslint-runtime-mismatch`, `qlty-local-check-ts-sandbox-false-positive` (281 body lines together).

Draft description: Use when Qlty fails oddly: Build errored with or without linter output, or a local qlty check reports TS5012 on files that pass in CI.

Cases that move to it:

- `outcome/outcome-rerun-cloud-check` (from `qlty-transient-build-error`)
- `trigger/qlty-transient-build-error--heldout` (from `qlty-transient-build-error`)
- `trigger/qlty-transient-build-error--tune` (from `qlty-transient-build-error`)
- `trigger/qlty-eslint-runtime-mismatch--heldout` (from `qlty-eslint-runtime-mismatch`)
- `trigger/qlty-eslint-runtime-mismatch--tune` (from `qlty-eslint-runtime-mismatch`)
- `trigger/qlty-local-check-ts-sandbox-false-positive--heldout` (from `qlty-local-check-ts-sandbox-false-positive`)
- `trigger/qlty-local-check-ts-sandbox-false-positive--tune` (from `qlty-local-check-ts-sandbox-false-positive`)

### `ci-failure-diagnosis`

Old: `ci-infrastructure-failure-diagnosis`, `ci-single-check-validation`, `codeql-cache-corruption` (269 body lines together).

Draft description: Use when CI fails but the diff may not be why: auth or pipeline start errors, one flaky-looking check, fork PRs, or a CodeQL database integrity error.

Cases that move to it:

- `trigger/ci-infrastructure-failure-diagnosis--heldout` (from `ci-infrastructure-failure-diagnosis`)
- `trigger/ci-infrastructure-failure-diagnosis--tune` (from `ci-infrastructure-failure-diagnosis`)
- `trigger/ci-single-check-validation--heldout` (from `ci-single-check-validation`)
- `trigger/ci-single-check-validation--tune` (from `ci-single-check-validation`)
- `trigger/codeql-cache-corruption--heldout` (from `codeql-cache-corruption`)
- `trigger/codeql-cache-corruption--tune` (from `codeql-cache-corruption`)

### `ci-execution-changes`

Old: `ci-infrastructure-refactoring`, `host-stack-infrastructure` (209 body lines together).

Draft description: Use when changing how CI or browser and memory suites execute rather than what they check: runner host or container, without Docker, a new mode or switch.

Cases that move to it:

- `trigger/ci-infrastructure-refactoring--heldout` (from `ci-infrastructure-refactoring`)
- `trigger/ci-infrastructure-refactoring--tune` (from `ci-infrastructure-refactoring`)
- `outcome/outcome-host-mode-baselines` (from `host-stack-infrastructure`)
- `trigger/host-stack-infrastructure--heldout` (from `host-stack-infrastructure`)
- `trigger/host-stack-infrastructure--tune` (from `host-stack-infrastructure`)

### `github-actions-checks`

Old: `github-actions-workflow-authoring`, `github-pr-workflow-approval-gate` (183 body lines together).

Draft description: Use when a check reports without running, never starts, waits for approval (action_required), or when writing workflow trigger filters.

Cases that move to it:

- `trigger/github-actions-workflow-authoring--heldout` (from `github-actions-workflow-authoring`)
- `trigger/github-actions-workflow-authoring--tune` (from `github-actions-workflow-authoring`)
- `trigger/github-pr-workflow-approval-gate--heldout` (from `github-pr-workflow-approval-gate`)
- `trigger/github-pr-workflow-approval-gate--tune` (from `github-pr-workflow-approval-gate`)

### `code-review`

Old: `code-review`, `review-thread-resolution-workflow` (931 body lines together).

Draft description: Use when answering, addressing or resolving PR review comments and threads, even if only the commands are wanted: load before giving them.

Cases that move to it:

- `outcome/outcome-resolve-before-green` (from `code-review`)
- `trigger/code-review--heldout` (from `code-review`)
- `trigger/code-review--tune` (from `code-review`)
- `outcome/outcome-resolve-before-green` (from `review-thread-resolution-workflow`)
- `trigger/review-thread-resolution-workflow--heldout` (from `review-thread-resolution-workflow`)
- `trigger/review-thread-resolution-workflow--tune` (from `review-thread-resolution-workflow`)

### `pr-merge-readiness`

Old: `github-pr-merge-readiness-audit`, `pr-batch-merge-validation`, `architectural-reconciliation` (310 body lines together).

Draft description: Use when a PR is behind or clashes with its base, several should land together, or you are asked if it can merge: load before giving any git update commands.

Cases that move to it:

- `trigger/github-pr-merge-readiness-audit--heldout` (from `github-pr-merge-readiness-audit`)
- `trigger/github-pr-merge-readiness-audit--tune` (from `github-pr-merge-readiness-audit`)
- `outcome/outcome-update-reviewed-branch` (from `pr-batch-merge-validation`)
- `trigger/pr-batch-merge-validation--heldout` (from `pr-batch-merge-validation`)
- `trigger/pr-batch-merge-validation--tune` (from `pr-batch-merge-validation`)
- `trigger/architectural-reconciliation--heldout` (from `architectural-reconciliation`)
- `trigger/architectural-reconciliation--tune` (from `architectural-reconciliation`)

### `documentation`

Old: `documentation-creation`, `documentation-sync` (841 body lines together).

Draft description: Use when documentation is missing, stale or outdated by a code change: write a suite from the code, or update what exists.

Cases that move to it:

- `trigger/documentation-creation--heldout` (from `documentation-creation`)
- `trigger/documentation-creation--tune` (from `documentation-creation`)
- `trigger/documentation-sync--heldout` (from `documentation-sync`)
- `trigger/documentation-sync--tune` (from `documentation-sync`)

### `gate-authoring`

Old: `adding-ci-gates`, `lint-rule-pattern-verification`, `depcruise-rule-alternative-disjointness`, `access-control-safety-testing`, `parser-library-preference`, `shell-command-verification-robustness` (646 body lines together).

Draft description: Use when adding or reviewing a CI gate, lint or architecture rule or check script: rollout, must-fail fixtures, bypass spellings, parsing files or commands.

Cases that move to it:

- `trigger/adding-ci-gates--heldout` (from `adding-ci-gates`)
- `trigger/adding-ci-gates--tune` (from `adding-ci-gates`)
- `trigger/lint-rule-pattern-verification--heldout` (from `lint-rule-pattern-verification`)
- `trigger/lint-rule-pattern-verification--tune` (from `lint-rule-pattern-verification`)
- `trigger/depcruise-rule-alternative-disjointness--heldout` (from `depcruise-rule-alternative-disjointness`)
- `trigger/depcruise-rule-alternative-disjointness--tune` (from `depcruise-rule-alternative-disjointness`)
- `trigger/access-control-safety-testing--heldout` (from `access-control-safety-testing`)
- `trigger/access-control-safety-testing--tune` (from `access-control-safety-testing`)
- `trigger/parser-library-preference--heldout` (from `parser-library-preference`)
- `trigger/parser-library-preference--tune` (from `parser-library-preference`)
- `trigger/shell-command-verification-robustness--heldout` (from `shell-command-verification-robustness`)
- `trigger/shell-command-verification-robustness--tune` (from `shell-command-verification-robustness`)

### `bats-test-workflow`

Old: `bats-test-workflow`, `bats-fixture-full-validation` (212 body lines together).

Draft description: Use when writing, running or debugging Bats tests, or before staging an edited helper, stub or fixture.

Cases that move to it:

- `trigger/bats-test-workflow--heldout` (from `bats-test-workflow`)
- `trigger/bats-test-workflow--tune` (from `bats-test-workflow`)
- `trigger/bats-fixture-full-validation--heldout` (from `bats-fixture-full-validation`)
- `trigger/bats-fixture-full-validation--tune` (from `bats-fixture-full-validation`)

### `test-hygiene`

Old: `test-discovery-contract`, `test-naming-and-fixture-clarity`, `integration-singleton-isolation` (319 body lines together).

Draft description: Use when a test never runs, its title disagrees with its fixture, or results depend on test order because module state or env outlives a test.

Cases that move to it:

- `trigger/test-discovery-contract--heldout` (from `test-discovery-contract`)
- `trigger/test-discovery-contract--tune` (from `test-discovery-contract`)
- `trigger/test-naming-and-fixture-clarity--heldout` (from `test-naming-and-fixture-clarity`)
- `trigger/test-naming-and-fixture-clarity--tune` (from `test-naming-and-fixture-clarity`)
- `trigger/integration-singleton-isolation--heldout` (from `integration-singleton-isolation`)
- `trigger/integration-singleton-isolation--tune` (from `integration-singleton-isolation`)

### `frontend-quality-workflow`

Old: `frontend-quality-workflow`, `husky-pre-commit-bypass`, `editorconfig-cyrillic-triage` (367 body lines together).

Draft description: Use when format, lint, type, duplication or line-length checks fail, or a commit or push hook fails or drags in unrelated files. No suppressions or bypasses.

Cases that move to it:

- `trigger/frontend-quality-workflow--heldout` (from `frontend-quality-workflow`)
- `trigger/frontend-quality-workflow--tune` (from `frontend-quality-workflow`)
- `trigger/husky-pre-commit-bypass--heldout` (from `husky-pre-commit-bypass`)
- `trigger/husky-pre-commit-bypass--tune` (from `husky-pre-commit-bypass`)
- `trigger/editorconfig-cyrillic-triage--heldout` (from `editorconfig-cyrillic-triage`)
- `trigger/editorconfig-cyrillic-triage--tune` (from `editorconfig-cyrillic-triage`)

### `library-public-api`

Old: `barrel-export-validation-testing`, `api-extractor-forgotten-export-resolution` (184 body lines together).

Draft description: Use when testing a barrel's exports and prop types, or a library build warns ae-forgotten-export or published types show any.

Cases that move to it:

- `trigger/barrel-export-validation-testing--heldout` (from `barrel-export-validation-testing`)
- `trigger/barrel-export-validation-testing--tune` (from `barrel-export-validation-testing`)
- `trigger/api-extractor-forgotten-export-resolution--heldout` (from `api-extractor-forgotten-export-resolution`)
- `trigger/api-extractor-forgotten-export-resolution--tune` (from `api-extractor-forgotten-export-resolution`)

### `frontend-performance`

Old: `frontend-performance-accessibility`, `performance-budget-calibration`, `deferred-di-reflect-metadata-optimization` (496 body lines together).

Draft description: Use when pages are slow, the bundle grows, Lighthouse or web-vitals drop, a size budget is set or never fails, or DI still lands eagerly. Routine a11y fixes.

Cases that move to it:

- `trigger/frontend-performance-accessibility--heldout` (from `frontend-performance-accessibility`)
- `trigger/frontend-performance-accessibility--tune` (from `frontend-performance-accessibility`)
- `outcome/outcome-script-budget-number` (from `performance-budget-calibration`)
- `trigger/performance-budget-calibration--heldout` (from `performance-budget-calibration`)
- `trigger/performance-budget-calibration--tune` (from `performance-budget-calibration`)
- `trigger/deferred-di-reflect-metadata-optimization--heldout` (from `deferred-di-reflect-metadata-optimization`)
- `trigger/deferred-di-reflect-metadata-optimization--tune` (from `deferred-di-reflect-metadata-optimization`)

### `complexity-management`

Old: `complexity-management`, `rca-component-structuring` (465 body lines together).

Draft description: Use when writing a growing component or when rust-code-analysis rejects a file (cyclomatic, cognitive, size, args): refactor, never raise the limit.

Cases that move to it:

- `trigger/complexity-management--heldout` (from `complexity-management`)
- `trigger/complexity-management--tune` (from `complexity-management`)
- `trigger/rca-component-structuring--heldout` (from `rca-component-structuring`)
- `trigger/rca-component-structuring--tune` (from `rca-component-structuring`)
