export const meta = {
  name: 'fe-sdlc-pr-until-green',
  description:
    'Loop a pushed PR until CI, the FR/NFR gate, AI reviewers and the six-reviewer gate pass.',
  whenToUse:
    'A feature is pushed to a PR branch.',
  phases: [
    { title: 'Snapshot', detail: 'pr-state.sh — one verdict per read' },
    { title: 'Request reviews', detail: 'request-ai-reviews.sh — cadence-aware mentions' },
    { title: 'Wait', detail: 'poll checks and in-flight reviews' },
    { title: 'Fix', detail: 'ci-fixer, then pr-comment-resolver' },
    { title: 'FR/NFR gate', detail: 'fe-sdlc-fr-nfr-review on the PR head — mandatory for every PR' },
    { title: 'Publish', detail: 'commit and push the working tree' },
    { title: 'Review gate', detail: 'six-reviewer review-gate skill on the final head — blocking before SUCCESS' },
  ],
}

// ---------------------------------------------------------------------------
// Arguments: a PR number, a PR URL, "<n> --reviewers cubic", or an object
// { pr, reviewers, requiredChecks, maxFixRounds, maxWaitRounds, maxGateRounds,
// waitSeconds }. The FR/NFR gate and the review gate have no opt-out: both are
// required on every PR. The review gate round cap is fixed at 5 per PR (see
// REVIEW_GATE_MAX_ROUNDS) and is not an option.
// ---------------------------------------------------------------------------
const OPTS = {
  pr: null,
  reviewers: 'coderabbit,cubic',
  requiredChecks: '',
  maxFixRounds: 5,
  maxWaitRounds: 6,
  maxRequestRounds: 3,
  maxGateRounds: 3,
  waitSeconds: 540,
}
function readArgs(raw) {
  if (raw == null) return
  if (typeof raw === 'number') { OPTS.pr = String(raw); return }
  if (typeof raw === 'object') {
    for (const k of Object.keys(OPTS)) if (raw[k] != null) OPTS[k] = raw[k]
    if (OPTS.pr != null) OPTS.pr = String(OPTS.pr).match(/(\d+)\s*$/)?.[1] ?? String(OPTS.pr)
    return
  }
  const tokens = String(raw).trim().split(/\s+/).filter(Boolean)
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i]
    if (t === '--reviewers') OPTS.reviewers = tokens[++i] ?? OPTS.reviewers
    else if (t === '--required-checks') OPTS.requiredChecks = tokens[++i] ?? ''
    else if (t === '--pr') OPTS.pr = tokens[++i] ?? null
    else if (/^(https?:\/\/\S+\/pull\/)?#?\d+$/.test(t)) OPTS.pr = t.match(/(\d+)$/)[1]
  }
}
readArgs(args)

// One rule for every plugin: a target (this PR) gets at most 5 review-gate
// rounds in total, counted by the record's `round`. Outer re-runs and new heads
// never reset the count and round 6 is never started.
const REVIEW_GATE_MAX_ROUNDS = 5
const GATE_ROLES = ['fr-nfr', 'code', 'security', 'performance', 'architecture', 'qa-ops']

// ---------------------------------------------------------------------------
// Prompt building blocks. Every agent resolves the plugin root itself: the
// workflow script has no filesystem access and the env var is only set when
// Claude Code invoked the plugin.
// ---------------------------------------------------------------------------
const PLUGIN_ROOT = [
  'First resolve the react-frontend-sdlc plugin root into a shell variable P and echo it:',
  '  P="$CLAUDE_PLUGIN_ROOT"',
  '  [ -n "$P" ] || P="$(ls -d ~/.claude/plugins/cache/*/react-frontend-sdlc/*/ 2>/dev/null | sort -V | tail -1)"',
  '  [ -n "$P" ] || P="$(find "$HOME" -maxdepth 8 -path "*/plugins/react-frontend-sdlc/.claude-plugin/plugin.json" 2>/dev/null | head -1 | xargs -r dirname | xargs -r dirname)"',
  'If P is empty, stop and return status BLOCKED with reason "plugin root not found".',
  'Run every plugin script as "$P/scripts/<name>.sh" (they are executable and self-contained).',
].join('\n')

const prFlag = () => (OPTS.pr ? `--pr ${OPTS.pr}` : '')
const reviewersFlag = () => `--reviewers ${OPTS.reviewers}`
const requiredFlag = () => (OPTS.requiredChecks ? `--required-checks "${OPTS.requiredChecks}"` : '')

const STATE_SCHEMA = {
  type: 'object',
  required: ['verdict', 'next', 'pr', 'head', 'ci', 'fr_nfr', 'unresolved', 'reviewers', 'notes'],
  properties: {
    pr: { type: 'integer' },
    url: { type: 'string' },
    head: { type: 'string' },
    verdict: { type: 'string', enum: ['READY', 'FIX', 'GATE', 'REQUEST', 'WAIT', 'BLOCKED'] },
    next: { type: 'string' },
    ci: {
      type: 'object',
      required: ['status', 'failing', 'pending', 'missing'],
      properties: {
        status: { type: 'string', enum: ['green', 'red', 'pending', 'none'] },
        failing: { type: 'array', items: { type: 'string' } },
        pending: { type: 'array', items: { type: 'string' } },
        missing: { type: 'array', items: { type: 'string' } },
      },
    },
    fr_nfr: {
      type: 'object',
      required: ['status'],
      properties: { status: { type: 'string', enum: ['success', 'failure', 'pending', 'missing'] } },
    },
    unresolved: { type: 'object', required: ['total'], properties: { total: { type: 'integer' } } },
    reviewers: {
      type: 'array',
      items: {
        type: 'object',
        required: ['name', 'status'],
        properties: {
          name: { type: 'string' },
          status: { type: 'string' },
          reason: { type: ['string', 'null'] },
          ack: { type: ['boolean', 'null'] },
        },
      },
    },
    notes: { type: 'array', items: { type: 'string' } },
  },
}

function snapshotPrompt(waitSeconds, waitVerdicts) {
  const wait = waitSeconds > 0
    ? `--wait-seconds ${waitSeconds} --interval-seconds 60 --wait-verdicts ${waitVerdicts}`
    : ''
  return [
    PLUGIN_ROOT,
    '',
    'Read the pull request finishing state with the bundled sensor and return its JSON verbatim as the structured output:',
    '',
    `  "$P/scripts/pr-state.sh" ${prFlag()} ${reviewersFlag()} ${requiredFlag()} ${wait} --json`,
    '',
    wait
      ? `The script polls for up to ${waitSeconds} seconds; run it with a ${Math.min(waitSeconds + 60, 600)}-second tool timeout and do not poll yourself.`
      : 'Run it exactly once.',
    'Do not edit anything, post anything, or interpret the verdict — the workflow decides. If the script exits non-zero, return',
    '{"verdict":"BLOCKED","next":"<the script\'s error line>","pr":0,"head":"","ci":{"status":"none","failing":[],"pending":[],"missing":[]},"fr_nfr":{"status":"missing"},"unresolved":{"total":0},"reviewers":[],"notes":[]}.',
  ].join('\n')
}

const REQUEST_SCHEMA = {
  type: 'object',
  required: ['requested', 'waiting', 'skipped'],
  properties: {
    requested: { type: 'array', items: { type: 'string' } },
    waiting: { type: 'array', items: { type: 'object', properties: { name: { type: 'string' }, minutes: { type: 'integer' } } } },
    skipped: { type: 'array', items: { type: 'object', properties: { name: { type: 'string' }, reason: { type: 'string' } } } },
    error: { type: ['string', 'null'] },
  },
}

function requestPrompt(state) {
  const cmd = String(state.next || '').replace(/^request-ai-reviews\.sh\s*/, '')
  return [
    PLUGIN_ROOT,
    '',
    'Post the review mentions the sensor asked for. Run exactly this command and nothing else that writes to GitHub:',
    '',
    `  "$P/scripts/request-ai-reviews.sh" ${cmd}`,
    '',
    'Parse its lines into the structured output: REQUESTED: <name> → requested[]; WAIT: <name> <m>m → waiting[{name, minutes}];',
    'SKIPPED: <name> — <reason> → skipped[{name, reason}]. On a non-zero exit put the error line in `error` and leave the arrays empty.',
    'Never post a mention by hand and never post twice.',
  ].join('\n')
}

const CI_SCHEMA = {
  type: 'object',
  required: ['status'],
  properties: {
    status: { type: 'string', enum: ['ALL-GREEN', 'FIXES-READY', 'SKIPPED-NO-CI', 'BLOCKED'] },
    summary: { type: 'string' },
    blocking_finding: { type: ['string', 'null'] },
    thread_gated: {
      type: 'array',
      items: { type: 'object', required: ['name', 'evidence'], properties: { name: { type: 'string' }, evidence: { type: 'string' } } },
    },
  },
}

const RESOLVER_SCHEMA = {
  type: 'object',
  required: ['remaining_unresolved', 'push_required'],
  properties: {
    remaining_unresolved: { type: 'integer' },
    push_required: { type: 'boolean' },
    blocked_threads: { type: 'integer' },
    summary: { type: 'string' },
  },
}

const PUBLISH_SCHEMA = {
  type: 'object',
  required: ['pushed'],
  properties: {
    pushed: { type: 'boolean' },
    head: { type: 'string' },
    message: { type: 'string' },
    reason: { type: ['string', 'null'] },
  },
}

function ciFixPrompt(state, iteration, failing, reportOnly) {
  return [
    ...(reportOnly ? ['Change no file in this dispatch: only report which of the failing checks are thread-gated.'] : []),
    `ci_fix iteration ${iteration}/${OPTS.maxFixRounds} on PR #${state.pr} (${state.url || ''}).`,
    `Failing checks reported by the sensor: ${failing.join(', ') || '(re-read with gh pr checks)'}.`,
    ...(reportOnly
      ? ['Poll `gh pr checks` and read the failure logs. Run no git.']
      : ['Follow your agent contract: poll `gh pr checks`, read the failure logs, fix the ROOT CAUSE in the working tree,',
         'verify locally through the profile make map, run no git, never suppress a finding or soften a check.']),
    'A check that passes only once review threads are resolved is not yours to fix and is not BLOCKED: name it in thread_gated with the check\'s own message quoted as evidence, and when no other check is red return ALL-GREEN.',
    'Return the contract status (ALL-GREEN | FIXES-READY | SKIPPED-NO-CI | BLOCKED) with a one-paragraph summary as the structured output.',
  ].join('\n')
}

function resolverPrompt(state, iteration, resolveOnly) {
  return [
    `comment_resolution iteration ${iteration}/${OPTS.maxFixRounds} on PR #${state.pr} (${state.url || ''}).`,
    'Comment source: the PR\'s own review threads (get-pr-comments.sh --unresolved-only --json; resolve the plugin root as your contract describes).',
    `Default branch: read it with \`gh repo view --json defaultBranchRef --jq .defaultBranchRef.name\`.`,
    `Unresolved threads at dispatch: ${state.unresolved?.total ?? 'unknown'}.`,
    `Checks that count for resolving a fixed thread: ${OPTS.requiredChecks || 'every check'}, never the BMAD FR/NFR Review Gate status. The sensor reports failing: ${(state.ci?.failing || []).join(', ') || 'none'}; pending: ${(state.ci?.pending || []).join(', ') || 'none'}; not reported yet: ${(state.ci?.missing || []).join(', ') || 'none'}. Ignore any other red or pending check.`,
    'For EVERY unresolved thread: fix the code in the working tree (with local verification) or post a reasoned reply via gh. Do not resolve a thread you fix now: it is resolved on the next pass, after the push and green checks on that head, as your contract describes. Never dismiss silently. Run no git.',
    ...(resolveOnly ? ['This is the resolve pass after a push: resolve the threads whose fix is pushed, change no code and leave any new thread for the next round.'] : []),
    'Return remaining_unresolved (from a fresh re-fetch), push_required, blocked_threads and a summary as the structured output.',
  ].join('\n')
}

function publishPrompt(state, iteration, changes) {
  return [
    `Publish round ${iteration}: commit and push the working-tree fixes on PR #${state.pr} (${state.url || ''}).`,
    `Changes to publish: ${changes.join(' and ')}.`,
    'Steps, in the repository root:',
    '1. `git status --porcelain` — if it prints nothing, return {"pushed": false, "reason": "clean tree"}.',
    '2. If `.claude/react-sdlc.yml` maps `make.format` to a target, run it (`make <target>`); skip with a note when the key is null or the file is absent.',
    '3. `git add -A` and commit with a Conventional Commits header under 100 characters that cites the task number the branch or PR body carries',
    '   (`Closes #N`, `(#N)`, or a leading `N-` in the branch name; fall back to the PR number):',
    '   `fix(<scope>): <what the fixes address> (#N)`. Keep the commit hook chain enabled — never pass --no-verify. If a hook fails, fix the cause and retry once.',
    '4. `git push origin HEAD` (add `--set-upstream` when the branch has no upstream). Never force-push, never push to the default branch.',
    'Return {"pushed": true, "head": "<new sha>", "message": "<header>"} or {"pushed": false, "reason": "<verbatim error>"}.',
  ].join('\n')
}

const REVIEW_GATE_SCHEMA = {
  type: 'object',
  required: ['result', 'head', 'rounds', 'check_exit', 'table', 'body_updated'],
  properties: {
    result: { type: 'string', enum: ['PASS', 'BLOCKED'] },
    head: { type: 'string' },
    rounds: { type: 'integer', minimum: 1, maximum: REVIEW_GATE_MAX_ROUNDS },
    check_exit: { type: 'integer' },
    table: { type: 'string' },
    body_updated: { type: 'boolean' },
    // Private detail rule: only REVIEW_GATE_FAIL lines, the single
    // REVIEW_GATE_ERROR line of an error exit (not 0 or 1) and finding ids with roles.
    // Never a security finding's text.
    failing: { type: 'array', items: { type: 'string' } },
    finding_ids: { type: 'array', items: { type: 'string' } },
  },
}

const CHECKER = 'python3 "$P/skills/review-gate/scripts/review_gate_check.py"'
const RECORD = '"$(git rev-parse --git-dir)/review-gate/$(git rev-parse HEAD).json"'

function reviewGatePrompt(state, used) {
  const next = used + 1
  return [
    PLUGIN_ROOT,
    '',
    `review_gate on PR #${state.pr} (${state.url || ''}), head ${state.head}. Rounds already used for this PR: ${used}/${REVIEW_GATE_MAX_ROUNDS}. The next record has round ${next}.`,
    `Reuse first: before computing or reserving any round, run the checker on the record for the current head:`,
    `  ${CHECKER} check --record ${RECORD} --head "$(git rev-parse HEAD)"`,
    `A check that fails only because the record was transcribed wrongly is corrected (Corrections in the record format) and run again: no round is spent. On exit 0 reuse that record: render the table, spend no round, and return result PASS with rounds = that record's round (even when it is round ${REVIEW_GATE_MAX_ROUNDS}). A record of the head that exits 1 starts no round: go on at step 4 of the review-gate skill\'s Loop with that record, before any round is computed or reserved and before the cap is applied; if it still exits 1, step 5 applies when its round is below 5, and at round 5 the run ends BLOCKED with no fix and no push. With that record run no reviewer first: go on at the On exit 1 line below. On any exit code other than 0 and 1 while a record file exists for this head, run no reviewer and stop as the exit 2 rule below says, with rounds = the highest round you can read from the records (at least 1). The ${REVIEW_GATE_MAX_ROUNDS}-round cap applies only when no passing record exists for the head, and only to starting a round.`,
    `Target identity: once a PR exists the target is "PR #${state.pr}"; rounds recorded earlier for "branch <name>" (this branch before the PR existed) count toward "PR #${state.pr}", so next = the highest round across both targets + 1.`,
    `Outer re-runs: this workflow may be a re-run, so read the records under "$(git rev-parse --git-dir)/review-gate/" whose target is "PR #${state.pr}" or "branch <name>"; the rounds used are the higher of ${used} and the highest record round, the .rejected files of the head or its ancestors included (review-gate skill, Rounds; in the first round after a rejected record every reviewer runs full). Use that number for the next round (highest + 1). When it is already ${REVIEW_GATE_MAX_ROUNDS} and there is no record for the head, do not start a round: return result BLOCKED with rounds ${REVIEW_GATE_MAX_ROUNDS} and check_exit 1.`,
    `Round rule: the PR gets ${REVIEW_GATE_MAX_ROUNDS} rounds in total, counted by the record's round (records whose target is "PR #${state.pr}", plus earlier "branch <name>" records). A new head never resets the count. Never start round ${REVIEW_GATE_MAX_ROUNDS + 1}; a failing round ${REVIEW_GATE_MAX_ROUNDS} ends BLOCKED.`,
    'Run the review-gate skill as "$P/skills/review-gate/SKILL.md" describes: six isolated reviewers (fr-nfr, code, security, performance, architecture, qa-ops) on the head commit, with the lens map in "$P/skills/review-gate/references/plugin-lenses.md".',
    `Each record carries plugin "react-frontend-sdlc", target "PR #${state.pr}", the round, the full 40-hex head_sha and commit values, and per reviewer a mode. The security summary is counts-only, e.g. "0 open, 3 re-verified fixed".`,
    `Modes: read the earlier records for this target under "$(git rev-parse --git-dir)/review-gate/". A reviewer whose latest entry passed the check, on an earlier head, re-runs in mode "delta" with reviewed_commit = the head it passed (it reviews reviewed_commit..head only). A reviewer that failed or had an open condition, and any reviewer whose latest entry did not pass the check, runs in mode "full".`,
    'After the replies of each round are collected, run the check at once on the CURRENT head, before anything is routed:',
    `  ${CHECKER} check --record ${RECORD} --head "$(git rev-parse HEAD)"`,
    'A record that fails only through a transcription error is first corrected, as the Corrections section of the record format says, and checked again in the same round.',
    'On exit 1, first close what needs no code change (a verified or owner-accepted condition gets `resolved` and `evidence`) and check again: exit 0 then passes with no push.',
    "Still exit 1: an entry that is missing, or that fails only because the reviewer's own reply breaks the record format, the reviewer could not run or an owner decision was missing that is recorded now, with nothing to fix in the code, has that reviewer run again on the same head in full mode as the next round, with no fix and no push (with findings or open conditions too, the push comes first and that reviewer runs again on the new head in full mode).",
    'Otherwise route every FAIL finding and open condition to the react-implementer agent, commit with hooks enabled and push (never force-push, never --no-verify), and run the next round on the new head; all of this below round 5 only, and at round 5 the run ends BLOCKED with no fix and no push.',
    'When a finding or condition can be closed only by an owner decision that is not recorded (a code change cannot close it), nothing is routed. Then, or when the implementer changes nothing, there is no next round: the run ends as BLOCKED at the current round and names that decision or fix as the next action.',
    'On exit 0 render the table and write it to the PR body:',
    `  ${CHECKER} render --record ${RECORD} --head "$(git rev-parse HEAD)"`,
    `Take the PR body with \`gh pr view ${state.pr} --json body --jq .body\`, replace its "## Review gate" section (up to the next "## " heading) with "## Review gate" plus the rendered table, or append that section when none exists, and save it with \`gh pr edit ${state.pr} --body-file <file>\`. Never put anything but the rendered table in the section.`,
    'Return result PASS only when the check exits 0, the table is non-empty and the body was updated (body_updated true); otherwise BLOCKED. Return head = `git rev-parse HEAD`, rounds = the round of the last record written, check_exit = the check exit code and table = the rendered Markdown.',
    'Run the checker with $P expanded to the absolute plugin root in the command text (python3 "<absolute plugin root>/skills/review-gate/scripts/review_gate_check.py" …), never a shell variable, so the call matches the path-scoped allow rule.',
    'Exit 2 rule. Any exit code of the check other than 0 and 1 (2, or a crash), the reuse check included, unless it comes from a transcription error or is exit 2 of the reuse check while no record file exists for the head (then the round starts normally; any other code stops there too) → stop at once (no fix, reviewer re-run or new round) and return result BLOCKED with check_exit = the exit code the check really returned, finding_ids empty, rounds = the round you just ran, or, when the reuse check stopped the run, the highest round you can read from the records (at least 1) and failing = the single REVIEW_GATE_ERROR line of its stderr, verbatim (empty when there is none).',
    'Private detail: `failing` carries only the REVIEW_GATE_FAIL lines or that REVIEW_GATE_ERROR line, `finding_ids` only finding ids with their role (for example "security:S2"). Never return, log or post a security finding text; the implementer reads detail from the local record. Never edit the record to make it pass.',
  ].join('\n')
}

// Only validated shapes reach an escalation: REVIEW_GATE_FAIL lines (the
// security reason is replaced) and bare finding ids; on exit 2 only the first
// line of the REVIEW_GATE_ERROR entry.
function errorLines(rg) {
  const line = (rg?.failing || []).map((l) => String(l).trim().split(/[\r\n\u2028\u2029]/)[0]).find((l) => /^REVIEW_GATE_ERROR: ./.test(l))
  return line ? [line.slice(0, 300)] : []
}

// Any exit code but 0 (pass) and 1 (failing round) is handled like exit 2.
const errorExit = (rg) => Number.isInteger(rg?.check_exit) && rg.check_exit !== 0 && rg.check_exit !== 1

function safeFailing(rg) {
  if (errorExit(rg)) return errorLines(rg)
  const lines = (rg?.failing || [])
    .filter((l) => typeof l === 'string' && new RegExp(`^REVIEW_GATE_FAIL: (${GATE_ROLES.join('|')}|record): .{1,200}$`).test(l))
    .map((l) => (l.startsWith('REVIEW_GATE_FAIL: security:') ? 'REVIEW_GATE_FAIL: security: see the local record' : l))
  const ids = (rg?.finding_ids || []).filter((i) => typeof i === 'string' && /^(?:[a-z-]+:)?[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/.test(i))
  return [...lines, ...(ids.length ? [`finding ids: ${ids.join(',')}`] : [])]
}

const tableOk = (t) => typeof t === 'string' && t.trim().length > 0 && t.includes('|') && GATE_ROLES.every((r) => t.includes(r))

const SHA40 = /^[0-9a-f]{40}$/
// The gate must report the full 40-hex head; the sensor may report an
// abbreviated one, so the comparison is by prefix.
const validHead = (h) => typeof h === 'string' && SHA40.test(h)
const sameHead = (full, sensor) => validHead(full) && typeof sensor === 'string' && sensor.length >= 7 && full.startsWith(sensor.toLowerCase())
const reportedRounds = (rg) => (Number.isInteger(rg?.rounds) && rg.rounds >= 1 ? rg.rounds : 0)
// The counter advances by at least one per invocation, whatever the agent
// reports, except on an exit 2 reply: it names the round it stopped at, also
// when it ran none.
const advanceReviewRounds = (rg) => {
  const least = errorExit(rg) && reportedRounds(rg) ? counters.review : counters.review + 1
  counters.review = Math.max(least, reportedRounds(rg))
}
const short = (h) => String(h).slice(0, 7)
// The gate may push fixes, so the sensor's head can be old: name the head the
// gate replied with when it is a full sha.
const gatedHead = (rg) => short(validHead(rg?.head) ? rg.head : state.head)

// The success result carries the table too; never the raw reply.
const gateSummary = (rg, withTable = false) => (rg ? { result: rg.result, head: rg.head, rounds: rg.rounds, check_exit: rg.check_exit, ...(withTable ? { table: typeof rg.table === 'string' ? rg.table : '' } : {}), failing: safeFailing(rg) } : null)

function capEscalation() {
  return report('ESCALATED', {
    escalation: escalation(`review gate used all ${REVIEW_GATE_MAX_ROUNDS} rounds for PR #${state.pr} (last head ${short(state.head)}); round ${REVIEW_GATE_MAX_ROUNDS + 1} is never started`, 'read the review-gate records under .git/review-gate/, resolve the failing reviewers by hand; a human decides how to continue'),
  })
}

// Returns an ESCALATED report for a gate answer that cannot be trusted, else null.
function gateProblem(rg) {
  const rounds = reportedRounds(rg)
  if (rounds > REVIEW_GATE_MAX_ROUNDS) {
    return report('ESCALATED', {
      escalation: escalation(`review gate reported round ${rounds}, above the cap of ${REVIEW_GATE_MAX_ROUNDS}`, 'the gate must never start round 6; inspect the records under .git/review-gate/ by hand'),
    })
  }
  if (errorExit(rg)) {
    return report('ESCALATED', {
      escalation: escalation(`review gate check exit ${rg.check_exit} on head ${gatedHead(rg)} — ${errorLines(rg)[0] || 'no REVIEW_GATE_ERROR line returned'}`, errorLines(rg).length ? 'repair the cause the checker names (an unreadable or invalid record), then re-run; the record is never edited to pass' : 'make the check command run (interpreter, plugin path, permissions), then re-run; the record is never edited to pass'),
      review_gate: gateSummary(rg),
    })
  }
  if (!rg || rg.result !== 'PASS' || rg.check_exit !== 0) {
    return report('ESCALATED', {
      escalation: escalation(`review gate BLOCKED on head ${gatedHead(rg)} — ${safeFailing(rg).join('; ') || 'no result'}`, 'resolve the failing reviewers (owner decision or fix), then re-run; the review gate is mandatory and cannot be skipped'),
      review_gate: gateSummary(rg),
    })
  }
  if (!validHead(rg.head)) {
    return report('ESCALATED', {
      escalation: escalation(`review gate PASS reported head "${short(rg.head)}", not a full 40-hex commit`, 'the record must carry the full head_sha; inspect the records under .git/review-gate/ by hand'),
      review_gate: gateSummary(rg),
    })
  }
  if (!tableOk(rg.table) || rg.body_updated !== true) {
    return report('ESCALATED', {
      escalation: escalation(`review gate PASS on head ${gatedHead(rg)} without a rendered table in the PR body`, 'run /fe-sdlc-review-gate, render the table with --head and write the "## Review gate" section by hand, then re-run'),
    })
  }
  return null
}

// The six-reviewer review gate is the final blocking step: SUCCESS requires a
// PASS recorded on the head the sensor reported, with the rendered table written
// to the PR body. A gate that pushed fixes moved the head, so the loop re-reads
// the PR (CI, threads, FR/NFR gate, reviewers); the PASS already recorded on the
// new head is reused, anything else runs the gate again from the next round.
async function runReviewGate() {
  if (counters.review >= REVIEW_GATE_MAX_ROUNDS) return capEscalation()
  phase('Review gate')
  const rg = await agent(reviewGatePrompt(state, counters.review), {
    label: `review-gate ${counters.review + 1}/${REVIEW_GATE_MAX_ROUNDS}`,
    phase: 'Review gate',
    schema: REVIEW_GATE_SCHEMA,
  })
  advanceReviewRounds(rg)
  const problem = gateProblem(rg)
  if (problem) return problem
  note(`review gate round ${counters.review}/${REVIEW_GATE_MAX_ROUNDS} → PASS head=${short(rg.head)}`)
  return { passed: rg }
}

// ---------------------------------------------------------------------------
// The loop.
// ---------------------------------------------------------------------------
const counters = { fix: 0, resolve: 0, wait: 0, request: 0, gate: 0, review: 0 }
const journal = []
const degradeNotes = new Set()
let unreachable = new Set()
let state = null

function note(line) { journal.push(line); log(line) }

function escalation(finding, action) {
  return [
    '=== SDLC ESCALATION ===',
    `stage: pr-until-green   iteration: fix ${counters.fix}/${OPTS.maxFixRounds}, gate ${counters.gate}/${OPTS.maxGateRounds}, resolve ${counters.resolve}/${OPTS.maxWaitRounds}, wait ${counters.wait}/${OPTS.maxWaitRounds}, request ${counters.request}/${OPTS.maxRequestRounds}, review_gate ${counters.review}/${REVIEW_GATE_MAX_ROUNDS}`,
    'exit_condition: CI green + BMAD FR/NFR Review Gate green on the head + 0 unresolved review threads + every reachable AI reviewer approves the head + review gate PASS on the head',
    'status: NOT MET',
    `blocking_finding: ${finding}`,
    `iteration_log: ${journal.join(' | ')}`,
    `recommended_action: ${action}`,
    '=== END ===',
  ].join('\n')
}

function report(result, extra) {
  return {
    result,
    pr: state?.pr ?? OPTS.pr,
    url: state?.url ?? null,
    head: state?.head ?? null,
    ci: state?.ci ?? null,
    reviewers: state?.reviewers ?? [],
    counters,
    degrade_notes: [...degradeNotes],
    journal,
    thread_gated: [...threadGated],
    ...extra,
  }
}

function dropUnreachable(names) {
  for (const n of names) unreachable.add(n)
  OPTS.reviewers = OPTS.reviewers.split(',').filter((r) => !unreachable.has(r)).join(',')
  if (!OPTS.reviewers) {
    degradeNotes.add('every AI reviewer is unreachable — reviews fall back to /fe-sdlc-review; no approval was obtained')
    OPTS.reviewers = 'qlty'
  }
}

const SENSOR_FIELDS = {
  head: (s) => typeof s.head === 'string',
  'ci.failing': (s) => Array.isArray(s.ci?.failing),
  'ci.pending': (s) => Array.isArray(s.ci?.pending),
  'ci.missing': (s) => Array.isArray(s.ci?.missing),
  'fr_nfr.status': (s) => typeof s.fr_nfr?.status === 'string',
  'unresolved.total': (s) => Number.isInteger(s.unresolved?.total),
  reviewers: (s) => Array.isArray(s.reviewers),
}
const missingSensorFields = (s) => Object.entries(SENSOR_FIELDS).filter(([, ok]) => !ok(s)).map(([name]) => name)

async function snapshot(waitSeconds, waitVerdicts) {
  phase(waitSeconds > 0 ? 'Wait' : 'Snapshot')
  const s = await agent(snapshotPrompt(waitSeconds, waitVerdicts || 'WAIT'), {
    label: waitSeconds > 0 ? `wait ${waitSeconds}s` : 'pr-state',
    phase: waitSeconds > 0 ? 'Wait' : 'Snapshot',
    schema: STATE_SCHEMA,
    effort: 'low',
  })
  if (!s) throw new Error('snapshot agent returned nothing')
  const missing = missingSensorFields(s)
  if (missing.length && s.verdict !== 'BLOCKED') {
    return { verdict: 'BLOCKED', next: `malformed sensor payload — missing ${missing.join(',')}`, pr: s.pr || 0, head: '', ci: { status: 'none', failing: [], pending: [], missing: [] }, fr_nfr: { status: 'missing' }, unresolved: { total: 0 }, reviewers: [], notes: [] }
  }
  if (!OPTS.pr && s.pr) OPTS.pr = String(s.pr)
  for (const n of s.notes || []) degradeNotes.add(n)
  return s
}

// Commit and push the working tree; returns an ESCALATED report when the push
// fails, null when it landed.
async function publish(changes, round) {
  phase('Publish')
  const pub = await agent(publishPrompt(state, round, changes), {
    label: `publish ${round}`,
    phase: 'Publish',
    schema: PUBLISH_SCHEMA,
  })
  if (!pub?.pushed) {
    return report('ESCALATED', { escalation: escalation(`push failed — ${pub?.reason || 'no result'}`, 'commit and push the working tree by hand, then re-run') })
  }
  note(`pushed ${String(pub.head || '').slice(0, 7)} "${pub.message || ''}"`)
  return null
}

// The BMAD FR/NFR gate is mandatory for every PR: the nested workflow runs the
// gate on exactly the PR head (it refuses a mismatched or dirty checkout), fixes
// every finding at its root cause, and posts the commit status. Fixes become a
// new head, which the sensor then reports as GATE again so the gate re-runs on
// the published code — only a gate run on a clean head can turn it green.
async function runGate() {
  if (counters.gate >= OPTS.maxGateRounds) {
    return report('ESCALATED', {
      escalation: escalation(`the BMAD FR/NFR Review Gate is still ${state.fr_nfr?.status || 'not green'} on head ${String(state.head).slice(0, 7)} after ${OPTS.maxGateRounds} gate rounds`, 'read the last fr-nfr-reviewer matrix and the gate PR comment; fix the unmet requirement by hand, then re-run'),
    })
  }
  counters.gate += 1
  phase('FR/NFR gate')
  let gate
  try {
    gate = await workflow('react-frontend-sdlc:fe-sdlc-fr-nfr-review', { pr: state.pr, head: state.head })
  } catch (e) {
    return report('ESCALATED', {
      escalation: escalation(`nested FR/NFR gate workflow unavailable: ${e?.message || e}`, `run /react-frontend-sdlc:fe-sdlc-fr-nfr-review --pr ${state.pr} --head ${state.head} by hand, then re-run`),
    })
  }
  if (!gate || gate.result === 'ESCALATED') {
    return report('ESCALATED', {
      escalation: escalation(`FR/NFR gate escalated on head ${String(state.head).slice(0, 7)} — ${gate?.escalation ? 'see the gate escalation block' : 'no result'}`, 'read the gate escalation block (the gate field), resolve it, then re-run; the gate is mandatory and cannot be skipped'),
      gate,
    })
  }
  for (const n of gate.degrade_notes || []) degradeNotes.add(n)
  const fixed = gate.fixed || []
  note(`fr-nfr gate ${counters.gate}/${OPTS.maxGateRounds} → ${gate.result} iterations=${gate.iterations ?? 0} fixed=${fixed.length}`)
  if (fixed.length) return publish(['FR/NFR gate fixes'], `gate ${counters.gate}`)
  return null
}

let requestsForHead = 0
let awaitingResolve = false
// Checks ci-fixer named as passing only once threads are resolved. While threads
// are open they neither block the resolve pass nor count as something to wait for.
const threadGated = new Set()
const withoutGated = (s, names) => ((s.unresolved?.total || 0) > 0 ? (names || []).filter((n) => !threadGated.has(n)) : names || [])
const failingNow = (s) => withoutGated(s, s.ci?.failing)
// A required check that has not reported yet is `missing`: it is waited for too.
const pendingNow = (s) => withoutGated(s, [...(s.ci?.pending || []), ...(s.ci?.missing || [])])
let askedGatedHead = null
// Only a check that is red now, with its own message quoted, is accepted.
const acceptGated = (s, ci) => {
  for (const g of ci?.thread_gated || []) if (failingNow(s).includes(g?.name) && String(g?.evidence || '').trim()) threadGated.add(g.name)
}
let passedGate = null
let lastHead = null

state = await snapshot(0)
while (true) {
  if (state.head !== lastHead) {
    lastHead = state.head
    requestsForHead = 0
    counters.wait = 0
    counters.resolve = 0
  }
  note(`head=${(state.head || '').slice(0, 7)} verdict=${state.verdict} next=${state.next}`)

  if (state.verdict === 'READY') {
    if (!['green', 'none'].includes(state.ci.status) || state.fr_nfr?.status !== 'success' || state.unresolved.total > 0 || state.reviewers.some((r) => !['APPROVED', 'SKIPPED'].includes(r.status))) {
      return report('ESCALATED', { escalation: escalation('sensor reported READY with contradicting facts', 'upgrade the plugin; the sensor and the workflow disagree') })
    }
    // A PASS already recorded on this very head (the gate pushed fixes, the PR was
    // re-read and is READY again) is reused: no new round is spent.
    const gated = passedGate && sameHead(passedGate.head, state.head) ? { passed: passedGate } : await runReviewGate()
    if (!gated.passed) return gated
    passedGate = gated.passed
    if (!sameHead(gated.passed.head, state.head)) {
      note(`review gate moved the head ${String(state.head).slice(0, 7)} → ${String(gated.passed.head).slice(0, 7)}; re-reading the PR`)
      state = await snapshot(0)
      continue
    }
    const skipped = (state.reviewers || []).filter((r) => r.status === 'SKIPPED')
    const result = degradeNotes.size || skipped.length || unreachable.size ? 'SUCCESS-WITH-REPORT' : 'SUCCESS'
    return report(result, { exit_condition: 'met', review_gate: gateSummary(gated.passed, true) })
  }

  if (state.verdict === 'BLOCKED') {
    return report('ESCALATED', { escalation: escalation(state.next, 'resolve the blocking PR state, then re-run the workflow') })
  }

  if (state.verdict === 'FIX') {
    // Only thread-gated checks red and no thread left: they have yet to re-run.
    const red = state.ci?.failing || []
    if (!(state.unresolved?.total || 0) && red.length && red.every((n) => threadGated.has(n))) {
      counters.resolve += 1
      if (counters.resolve > OPTS.maxWaitRounds) {
        return report('ESCALATED', { escalation: escalation(`resolve budget exhausted with thread-gated checks still red: ${red.join(', ')}`, 're-run or inspect those checks, then re-run') })
      }
      state = await snapshot(Math.min(120, OPTS.waitSeconds), 'FIX')
      continue
    }
    if (counters.fix >= OPTS.maxFixRounds && !(awaitingResolve && !failingNow(state).length)) {
      // A check that waits for the threads may turn red only after the last
      // push: ask once per head, changing nothing, before giving up.
      if (awaitingResolve && (state.unresolved?.total || 0) > 0 && askedGatedHead !== state.head) {
        askedGatedHead = state.head
        const ci = await agent(ciFixPrompt(state, counters.fix, failingNow(state), true), { label: 'ci-fixer gated-check', phase: 'Fix', agentType: 'react-frontend-sdlc:ci-fixer', schema: CI_SCHEMA })
        // Anything but ALL-GREEN means work remains: nothing more is allowed.
        if (ci?.status === 'ALL-GREEN') {
          acceptGated(state, ci)
          if (!failingNow(state).length) continue
        }
      }
      return report('ESCALATED', {
        escalation: escalation(`fix budget exhausted with: ${state.next}`, 'inspect the remaining failing checks and threads by hand, then re-run'),
      })
    }
    // A resolve pass (after a push, or while checks are still pending) spends no
    // fix round. There are at most maxWaitRounds of them per head.
    const resolveOnly = awaitingResolve && !failingNow(state).length
    const startedPending = pendingNow(state).length > 0
    awaitingResolve = false
    if (!resolveOnly) counters.fix += 1
    else if ((counters.resolve += 1) > OPTS.maxWaitRounds) {
      return report('ESCALATED', { escalation: escalation(`resolve budget exhausted with checks still pending: ${pendingNow(state).join(', ') || 'none at the last reading'}`, 'find out why the checks do not finish, then re-run') })
    }
    phase('Fix')
    const changes = []
    if (failingNow(state).length) {
      const ci = await agent(ciFixPrompt(state, counters.fix, failingNow(state)), {
        label: `ci-fixer ${counters.fix}/${OPTS.maxFixRounds}`,
        phase: 'Fix',
        agentType: 'react-frontend-sdlc:ci-fixer',
        schema: CI_SCHEMA,
      })
      if (!ci || ci.status === 'BLOCKED') {
        return report('ESCALATED', {
          escalation: escalation(`ci-fixer BLOCKED — ${ci?.blocking_finding || ci?.summary || 'no result'}`, 'fix the blocking cause (gh auth, missing PR, protected workflow) and re-run'),
        })
      }
      if (ci.status === 'SKIPPED-NO-CI') degradeNotes.add('CI stage skipped: the PR reports no checks')
      if (ci.status === 'FIXES-READY') changes.push('CI fixes')
      acceptGated(state, ci)
      note(`ci-fixer → ${ci.status}`)
    }
    if ((state.unresolved?.total || 0) > 0) {
      const cr = await agent(resolverPrompt(state, counters.fix, resolveOnly), {
        label: `pr-comment-resolver${resolveOnly ? ' resolve' : ''} ${counters.fix}/${OPTS.maxFixRounds}`,
        phase: 'Fix',
        agentType: 'react-frontend-sdlc:pr-comment-resolver',
        schema: RESOLVER_SCHEMA,
      })
      if (!cr) return report('ESCALATED', { escalation: escalation('pr-comment-resolver returned nothing', 'inspect the unresolved threads by hand') })
      if (cr.push_required) changes.push('review-thread fixes')
      note(`resolver → remaining=${cr.remaining_unresolved} push=${cr.push_required} blocked=${cr.blocked_threads ?? 0}`)
    }
    if (changes.length) {
      const failed = await publish(changes, counters.fix)
      if (failed) return failed
    } else {
      note('nothing to publish; re-reading state')
    }
    state = await snapshot(0)
    // Marked after any push; a check that is still red keeps the next round
    // a counted fix round.
    if ((state.unresolved?.total || 0) > 0) {
      if (changes.length) {
        awaitingResolve = !resolveOnly
      } else if (!failingNow(state).length && (pendingNow(state).length || (resolveOnly && startedPending))) {
        // Also when they turned green during the resolve pass: one more pass.
        awaitingResolve = true
      }
    }
    continue
  }

  if (state.verdict === 'GATE') {
    const halted = await runGate()
    if (halted) return halted
    state = await snapshot(0)
    continue
  }

  if (state.verdict === 'REQUEST') {
    if (requestsForHead >= OPTS.maxRequestRounds) {
      const notApproved = (state.reviewers || []).filter((r) => r.status === 'NOT_APPROVED').map((r) => r.name)
      if (notApproved.length) {
        return report('ESCALATED', {
          escalation: escalation(`${notApproved.join(',')} reviewed head ${String(state.head).slice(0, 7)} and did not approve after ${OPTS.maxRequestRounds} re-review requests`, 'read the reviewer\'s latest review; its findings are outside the resolved threads'),
        })
      }
      const silent = (state.reviewers || []).filter((r) => ['NONE', 'STALE', 'REQUESTED'].includes(r.status)).map((r) => r.name)
      degradeNotes.add(`${silent.join(',')} did not review head ${String(state.head).slice(0, 7)} after ${OPTS.maxRequestRounds} requests — reported as missing, not passed`)
      dropUnreachable(silent)
      note(`request budget spent for this head; continuing without ${silent.join(',')}`)
      state = await snapshot(0)
      continue
    }
    requestsForHead += 1
    counters.request = Math.max(counters.request, requestsForHead)
    phase('Request reviews')
    const req = await agent(requestPrompt(state), { label: `request ${requestsForHead}`, phase: 'Request reviews', schema: REQUEST_SCHEMA, effort: 'low' })
    if (!req || req.error) {
      return report('ESCALATED', { escalation: escalation(`request-ai-reviews.sh failed — ${req?.error || 'no result'}`, 'check gh auth and the bot app installation, then re-run') })
    }
    for (const s of req.skipped || []) degradeNotes.add(`${s.name}: ${s.reason}`)
    if ((req.skipped || []).length) dropUnreachable(req.skipped.map((s) => s.name))
    note(`requested=${(req.requested || []).join(',') || '-'} waiting=${(req.waiting || []).map((w) => `${w.name}:${w.minutes}m`).join(',') || '-'} skipped=${(req.skipped || []).map((s) => s.name).join(',') || '-'}`)
    const waitMin = Math.max(0, ...(req.waiting || []).map((w) => w.minutes || 0))
    if (!(req.requested || []).length && waitMin > 0) {
      counters.wait += 1
      if (counters.wait > OPTS.maxWaitRounds) {
        return report('ESCALATED', { escalation: escalation('wait budget exhausted inside the CodeRabbit request interval', 'wait for the interval to lapse and re-run, or pass --reviewers cubic') })
      }
      state = await snapshot(Math.min(waitMin * 60, OPTS.waitSeconds), 'WAIT,REQUEST')
      continue
    }
    state = await snapshot(Math.min(120, OPTS.waitSeconds))
    continue
  }

  if (state.verdict === 'WAIT') {
    counters.wait += 1
    if (counters.wait > OPTS.maxWaitRounds) {
      const pendingReviews = (state.reviewers || []).filter((r) => r.status === 'REQUESTED').map((r) => r.name)
      const pendingChecks = state.ci?.pending || []
      if (pendingReviews.length && !pendingChecks.length) {
        degradeNotes.add(`${pendingReviews.join(',')} acknowledged but never reviewed head ${String(state.head).slice(0, 7)} within ${OPTS.maxWaitRounds} wait rounds — reported as missing, not passed`)
        dropUnreachable(pendingReviews)
        state = await snapshot(0)
        continue
      }
      return report('ESCALATED', { escalation: escalation(`wait budget exhausted: ${state.next}`, 'check the stuck CI jobs or reviewer apps, then re-run') })
    }
    state = await snapshot(OPTS.waitSeconds)
    continue
  }

  return report('ESCALATED', { escalation: escalation(`unknown verdict ${state.verdict}`, 'upgrade the plugin; the sensor and the workflow disagree') })
}
