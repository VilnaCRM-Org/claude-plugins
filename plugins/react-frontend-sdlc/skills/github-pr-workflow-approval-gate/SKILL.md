---
name: github-pr-workflow-approval-gate
description: "Use when checks or workflow runs on a PR wait and never start or report: runs awaiting approval (action_required) and who has to approve them."
---

# GitHub PR workflow approval gate

## Profile keys consumed

- `project.repo`
- `ci.required_checks`

## Overview

A repository can require manual approval before it runs workflows triggered by a pull request. Those
runs land in `action_required` and never execute, so the checks they would report simply do not
appear — the merge stays blocked by a required check that is missing rather than failing. Nothing on
the PR page says so plainly, which is what makes it a silent blocker.

## When to use

- Merge status is pending or blocked and no check is red.
- A required check named in `ci.required_checks` is listed as expected but has never reported on
  this head.
- Fresh commits were pushed to a PR branch and the runs wait for approval before triage is meaningful.
- Not for: a run that started and failed — that is a real failure, fix its cause.

## Applicability by repository shape

- **React SPA shape** (feature modules under the source root, a bootable app, an aggregate CI
  target): yes — many required checks are `pull_request`-triggered, so an unapproved run withholds
  the check entirely; the listing below is repository-agnostic.
- **Next.js app shape** (routed pages, no aggregate duplication gate): yes — as described.
- **Component-library shape** (Storybook-first, no bootable app, published package): yes — as
  described.

## Procedure

1. Resolve the repository from the checkout so the commands work anywhere. It must agree with
   `project.repo`.

   ```bash
   REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
   ```

2. List the runs that are waiting, with branch, author and head, so a maintainer can see what is
   being withheld.

   ```bash
   gh api --paginate "repos/$REPO/actions/runs?status=action_required&per_page=100" \
     --jq '.workflow_runs[] | {name, head_branch, actor: .actor.login, head_sha, html_url}'
   ```

3. A maintainer approves each run on its page (`html_url`) after reading that pull request's diff.
   Do not approve runs yourself and do not hand over a command that does: report the list and name
   who has to act.

4. Once the maintainer has approved and the runs have started, re-read the check status, and only
   then judge merge readiness. A run approved a moment ago reports nothing yet, so an immediate
   re-check looks identical to the blocked state.

## Why the state exists

The approval requirement is a repository or organisation security setting, not a property of the
workflow file — it exists so a pull request cannot make a repository's runners execute unreviewed
code. The approval means a person has looked at this diff. Do not
try to route around it by changing a workflow's trigger away from `pull_request`; that would remove
the check from the pull request, which is the opposite of what merge readiness needs.

## Common mistakes

- Reading the checks tab and concluding the pipeline is green when the run never started.
- Treating one approval as final: every push to the branch can create new runs that queue in the
  same state, so list again after each significant push.
- Filtering the run list by workflow name and missing runs from workflows you did not expect to be
  triggered.
- Listing runs without the `status` query parameter and without `--paginate` — one unfiltered page
  holds only the most recent runs of every status, so a busy repository's waiting runs are dropped
  and the listing reports a clean state it never checked.
