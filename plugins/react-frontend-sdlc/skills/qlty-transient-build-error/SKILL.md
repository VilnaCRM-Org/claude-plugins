---
name: qlty-transient-build-error
description: "Use when the Qlty check errors while its own analysis reports no findings: likely a service fault rather than the code."
---

# Qlty transient cloud build error

## Profile keys consumed

- `make.format`
- `ci.required_checks`

## Overview

Qlty Cloud sometimes fails to complete its pipeline and reports a red status while the inline
analysis comment shows a clean run. That mismatch is a candidate signal for an infrastructure
failure — but it is not proof, because a linter that crashes at rule-load time produces the same
status text. The build log is what separates them, and a retry is a single, evidence-backed attempt,
never a habit.

## When to use

- Qlty status is `failure` with `Build errored. Check the log for more information.`
- Qlty's inline analysis comment shows no findings, and the reported duration is near zero.
- Every other check listed in `ci.required_checks` on the same head commit is green.
- Not for: a red Qlty status whose build log contains linter stderr — that is a runtime-version
  mismatch and is fixed by pinning, not by retrying.

## Applicability by repository shape

- **React SPA shape** (feature modules under the source root, a bootable app, an aggregate CI
  target): partial — `.qlty/qlty.toml` is present but untracked, and the only Makefile entry points
  are a qlty formatting target and the target mapped by `make.format` that calls it; the cloud check
  behaves as described where it is enabled.
- **Next.js app shape** (routed pages, no aggregate duplication gate): yes — `.qlty/qlty.toml` is
  tracked and, per its own header, drives both the Qlty CLI and Qlty Cloud.
- **Component-library shape** (Storybook-first, no bootable app, published package): yes —
  `.qlty/qlty.toml` is tracked (via a `.gitignore` negation) and drives the same cloud check.

## Telling the two failure modes apart

| Evidence in the cloud build log | Verdict          | Action                      |
| ------------------------------- | ---------------- | --------------------------- |
| Linter stderr plus a stack      | Real crash       | Fix the cause (pin runtime) |
| Findings listed                 | Real findings    | Fix the code                |
| No tool output, pipeline aborts | Candidate outage | Retry once or report        |
| Log unavailable                 | Unknown          | Get the log; do not guess   |

Never infer the verdict from the status text alone: it is byte-identical across all four rows.

## Retrying once

Qlty reports on the pull request with commit statuses, and its documentation describes no button,
comment or write API that rebuilds a failed analysis. GitHub lets only the app that owns a check
run ask for it again. Never push an empty commit, or close and reopen the pull request, to force a
build.

1. If the failed check or its build page offers a re-run control, use it, once at most.
2. Otherwise the next real push starts a new analysis. Say so, and carry on with real work.
3. With nothing left to push, report `BLOCKED`: the check's name, its URL, and what a maintainer
   has to do (re-run the build if Qlty offers it to them, or ask Qlty support).

If a second run reports the same status, the cause is not transient: read the log, and treat what
it shows as the defect.

## Common mistakes

- Reading a red status as broken code before opening the inline comment and the log.
- Writing code changes to "fix" an aborted pipeline — there is nothing in the diff to fix.
- Making a commit only to start a build — it adds history and proves nothing about the change.
- Waiting indefinitely for self-correction — with no re-run and nothing to push, report it.
