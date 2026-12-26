---
name: review-thread-resolution-workflow
description: "Use when answering or resolving PR review threads, even if only the commands are wanted: load before giving them. What to reply or decline, when resolving is safe, and why threads go missing."
---

# Review thread resolution workflow

## Profile keys consumed

- `make.pr_comments`
- `ci.required_checks`
- `framework.package_manager`

Thread enumeration goes through the target mapped by `make.pr_comments`; skip that step with a
recorded note when the key maps to `null` and enumerate with the GitHub CLI instead. Generic
tooling (`gh`, `git`) may be invoked directly.

## No resolving before the checks are green

A thread with a fix is resolved only on the pushed green head; a declined or answered thread, where nothing was changed, is resolved right after the reply.
Resolved means verified. A deadline or a wish for a clean-looking PR does not change this. Until the
checks are green, do not run or hand over anything that resolves a thread with a fix, or all threads
at once, with or without a caveat. Listing threads and drafting replies can happen meanwhile.

One exception: a required check that passes only once review threads are resolved cannot go green
first. With every other check green on the pushed head, resolve, then confirm that check turns green.

## Overview

A resolved thread is a claim: the concern is addressed and the fix is verified. That claim only
holds if the thread was read and given an explicit outcome, and, where code changed, resolved after CI
went terminal and green on the pushed head. Resolving on read turns the resolved state into noise.

## When to use

- A pull request has more than a handful of open threads, especially across several review bots.
- One reviewer's threads were handled and the others were never enumerated.
- Threads were resolved and then reopened because CI failed on the pushed fix.
- A reviewer finding will deliberately not be actioned and needs a defensible answer.
- Not for: a single trivial thread — answer it directly, under the same resolve rule.

## Applicability by repository shape

- **React SPA shape** (feature modules under the source root, a bootable app, an aggregate CI
  target): yes — a `make.pr_comments` target wrapping a review-thread script, accepting an optional
  pull-request number and a text/json/markdown format; see the pagination gotcha below.
- **Next.js app shape** (routed pages, no aggregate duplication gate): yes — same mapped target,
  same formats, its own copy of the script; its GraphQL query already pages review threads
  correctly.
- **Component-library shape** (Storybook-first, no bootable app, published package): partial — no
  mapped `make.pr_comments` target; enumerate threads with the GitHub CLI instead.

```bash # profile-example
# With a profile whose make.pr_comments maps to the `pr-comments` target:
make pr-comments PR=123 FORMAT=json
```

## Procedure

1. **Enumerate every thread first, from every reviewer.** Never work from one bot's comment list.
   The common failure is handling four threads from one reviewer while a dozen more sit open under
   two others.
2. **Give each thread exactly one recorded outcome** before touching the keyboard on the next: fixed
   in code, replied with reasoning and deliberately unchanged, or deferred to a filed ticket. A
   thread with no recorded outcome is not ready to resolve.
3. **Fix causes, not symptoms.** A reviewer finding is satisfied by changing the code or by a
   reasoned reply — never by relaxing the gate that would have caught it and never by an inline lint
   or type-check suppression directive.
4. **Push everything, then reply on the threads.** Replies land before resolution so the reasoning
   is visible on threads that will not change.
5. **Wait for CI to go terminal and green on the pushed head** — the full set named by
   `ci.required_checks`. Not "mostly green", not "the relevant jobs" — a review fix routinely trips
   an unrelated gate.
6. **Resolve the fixed set in one pass.** Simultaneous resolution across reviewers means every
   fixed thread carries the same verified CI run behind it.

## Gotchas

- **Thread listing is capped, and the bundled script refuses rather than truncates.** GitHub's
  GraphQL connections cap `first` at 100. The bundled listing script resolved from
  `make.pr_comments` requests `reviewThreads(first: 100)` — plus `comments(first: 100)` on each
  thread and on the pull request — and requests `pageInfo { hasNextPage }` on every one of them. It
  does **not** page: when any connection reports `hasNextPage` it dies with a message naming the
  cap, because a truncated fetch could report "0 unresolved" while threads sit past the first page.
  Cursor-based paging is not implemented in any shape today. So on a pull request that large the
  listing gives no count at all — split the pull request, or fetch the remaining pages by hand — and
  never read a failed or refused listing as "no unresolved threads".
- A reviewer bot that rewrites the pull-request body on push silently drops issue-closing keywords
  added by hand. Keep those keywords in the commit messages, and set the body after the final push.
- Findings that assume a toolchain the repository does not use (npm/yarn commands when the profile's
  `framework.package_manager` is something else) are answered on the thread with the reason, not
  silently ignored.

## Threads where nothing was changed

A thread with a fix is resolved only on the pushed green head; a declined or answered thread, where nothing was changed, is resolved right after the reply.

- A declined finding or an answered question: post the reasoning, then resolve.
- A deferred improvement: file the follow-up ticket, link it in the reply, then resolve.

## Common mistakes

- Resolving threads with a fix while checks are still queued — wait for the run on the pushed head to reach a
  terminal state first.
- Resolving a thread that was never read because a bot summary implied it was minor — enumerate the
  threads from the listing, not from the summary.
- Answering "will not change" threads by resolving them silently — post the reasoning on the thread
  before resolving it.
- Treating an empty listing as proof of zero open threads — check the query's exit status and its
  page count before believing it.
