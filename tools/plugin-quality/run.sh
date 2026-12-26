#!/usr/bin/env bash
# Local entrypoint of the prompt-quality guardrails; the paid judge only on request.
#   ./run.sh                 deterministic tiers only
#   ./run.sh --judge         those, then the LLM-judge (uses your claude login)
#   ./run.sh --judge-only    LLM-judge only
#   ./run.sh --no-judge      the default, kept for existing callers
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

JUDGE=0
NO_JUDGE=0
JUDGE_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --judge) JUDGE=1 ;;
    --no-judge) NO_JUDGE=1 ;;
    --judge-only) JUDGE_ONLY=1 ;;
    *) echo "unknown flag: $arg" >&2; exit 2 ;;
  esac
done

if [ "$NO_JUDGE" -eq 1 ] && [ $((JUDGE + JUDGE_ONLY)) -gt 0 ]; then
  echo 'error: --no-judge excludes --judge and --judge-only' >&2
  exit 2
fi

if [ "$JUDGE_ONLY" -eq 0 ]; then
  echo "== Tier 1: static lint =="
  python3 lint/lint_all.py

  echo "== Self-tests (validators + judge engine) =="
  python3 -m unittest discover -s tests

  echo "== Tier 2: claude plugin validate (best-effort) =="
  if command -v claude >/dev/null 2>&1; then
    for dir in ../../plugins/*/; do
      [ -f "${dir}.claude-plugin/plugin.json" ] || continue
      claude plugin validate "$dir" --strict || echo "  (validate reported issues or is auth-gated — see above)"
    done
  else
    echo "  SKIP: claude CLI not on PATH"
  fi
fi

if [ $((JUDGE + JUDGE_ONLY)) -gt 0 ]; then
  echo "== Tier 3: LLM-as-judge (sonnet) =="
  if command -v claude >/dev/null 2>&1; then
    # No `|| true`: a judge crash, auth failure, or blocking verdict must surface
    # as a non-zero exit, not be swallowed into a false-green for the gate tier.
    python3 judge/run_judge.py --gate --jobs "${JUDGE_JOBS:-6}" --report judge-report.md
    echo "  report: $HERE/judge-report.md"
  else
    echo "  SKIP: claude CLI not on PATH"
  fi
fi
