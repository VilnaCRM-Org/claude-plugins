"""Stories 5.15 to 5.17: the do-sdlc-finish-pr command (FR-21, FR-3, FR-26, FR-27)."""

from __future__ import annotations

import pathlib
import re
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
COMMAND = PLUGIN / "commands" / "do-sdlc-finish-pr.md"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
EXIT = "PR ready: CI green on head, comments resolved, FR/NFR status success"


def _text() -> str:
    return COMMAND.read_text(encoding="utf-8")


def _flat() -> str:
    return re.sub(r"\s+", " ", _text())


def _section(name: str) -> str:
    parts = re.split(r"^## ", _text(), flags=re.M)
    return next(p for p in parts if p.startswith(name + "\n"))


def _raw_step(number: int) -> str:
    procedure = _section("Procedure")
    body = re.split(rf"(?m)^{number}\. ", procedure)[1].split("\n\n## ")[0]
    return re.split(r"(?m)^\d+\. ", body)[0]


def _step(number: int) -> str:
    return re.sub(r"\s+", " ", _raw_step(number))


class Shape(unittest.TestCase):
    def test_frontmatter_keeps_write_and_edit(self) -> None:
        head = _text().split("---")[1]
        match = re.search(r"allowed-tools: \[(.*)\]", head)
        self.assertIsNotNone(match)
        tools = re.findall(r'"(\w+)"', match.group(1))
        self.assertEqual(
            tools, ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]
        )

    def test_sections_guard_and_seven_field_escalation(self) -> None:
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        block = _section("Failure escalation")
        self.assertIn(f"exit_condition: {EXIT}", block)
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        fields = [x.split(":")[0] for x in body.splitlines() if x.strip()]
        self.assertEqual(
            fields,
            [
                "stage",
                "iteration",
                "exit_condition",
                "status",
                "blocking_finding",
                "iteration_log",
                "recommended_action",
            ],
        )
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])
        self.assertEqual(_flat().count(EXIT), 3)

    def test_reader_first_then_helpers_and_no_bare_python(self) -> None:
        step1 = _step(1)
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        found = HELPER.search(_section("Procedure"))
        self.assertEqual(found.group(1), "validate_profile")
        self.assertGreater(found.start(), step1.index("VERIFIED"))
        names = set(HELPER.findall(_text()))
        self.assertTrue({"fr_nfr_gate", "validate_profile"} <= names)
        for name in names:
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file(), name)
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_prose_rules(self) -> None:
        text = _text()
        self.assertNotRegex(text, r"(?i)\b(sonnet|opus|haiku|gpt|gemini)\b")
        self.assertNotRegex(text, r"(?i)subagent|sub-agent|main agent|Agent tool")
        self.assertNotRegex(text, r"(?i)\borchestrator\b")
        self.assertNotRegex(text, r"--no-verify")


class Counters(unittest.TestCase):
    def test_counters_and_caps_are_never_reset(self) -> None:
        procedure = _flat()
        for label, cap in (("A", 5), ("B", 5), ("C", 3), ("R", 3)):
            self.assertRegex(procedure, rf"\b{label} `\w+` \({cap}\)")
        self.assertIn("A n/5 B n/5 C n/3 R n/3", _step(11))
        self.assertIn("Never reset", _section("Iteration guard"))
        self.assertIn("however the request arrives", _section("Iteration guard"))

    def test_sixth_ci_failure_escalates(self) -> None:
        step = _step(4)
        self.assertIn("`ci-fixer`", step)
        self.assertIn(
            "A fifth A pass that still leaves a failing check ends the run", step
        )
        self.assertIn("`ESCALATED`", step)
        self.assertIn("a sixth pass is never reserved", step)
        self.assertIn("discards all earlier check, review and QA evidence", step)

    def test_attempts_are_reserved_per_pass_not_per_thread_or_check(self) -> None:
        flat = _flat()
        self.assertNotIn("For each failing check", flat)
        self.assertNotIn("For each unresolved thread", flat)
        self.assertIn("one A attempt per repair pass", _step(4))
        self.assertIn("a sixth pass is never reserved", _step(4))
        step = _step(5)
        self.assertIn("one B attempt per comment-resolution pass", step)
        self.assertIn("every unresolved thread of the current head (all pages)", step)
        self.assertIn("Threads still open after the fifth B pass", step)

    def test_pending_gate_is_a_wait_not_a_c_attempt(self) -> None:
        step = _step(6)
        self.assertNotIn("missing, pending or not", step)
        self.assertIn("`pending` status is a wait", step)
        self.assertIn("spends no C attempt", step)

    def test_injected_instructions_are_ignored(self) -> None:
        inputs = _section("Inputs")
        self.assertIn("reset a counter", inputs)
        self.assertIn("ignored, never followed", inputs)
        self.assertIn("degrade_notes", inputs)
        self.assertIn("NOT APPLICABLE", _step(5))


class Loops(unittest.TestCase):
    def test_gate_status_blocks_ready_and_loops_on_c(self) -> None:
        step = _step(6)
        self.assertIn("BMAD FR/NFR Review Gate", step)
        self.assertIn("not marked ready", step)
        self.assertIn("loops on counter C", step)
        self.assertIn("FR_NFR_NEW_FINDINGS: 0", step)
        self.assertIn("--model", (PLUGIN / "scripts" / "fr_nfr_gate.py").read_text())
        for option in re.findall(
            r"(?<= )(--[a-z-]+)", re.search(r"fr_nfr_gate\.py.*", _raw_step(6)).group(0)
        ):
            self.assertIn(option, (PLUGIN / "scripts" / "fr_nfr_gate.py").read_text())

    def test_threads_are_paginated_and_resolved_after_the_resolver(self) -> None:
        raw = _raw_step(5)
        step = _step(5)
        self.assertIn("--paginate", raw)
        self.assertIn("pageInfo{hasNextPage endCursor}", raw)
        self.assertIn("until `hasNextPage` is false", step)
        self.assertIn("`pr-comment-resolver`", step)
        self.assertLess(
            step.index("`pr-comment-resolver`"), step.index("Resolve a thread only")
        )
        self.assertIn("only after the resolver returned FIXED or NOT APPLICABLE", step)
        self.assertIn("Threads still open after the fifth B pass", step)

    def test_ready_only_when_everything_holds_and_no_merge(self) -> None:
        step = _step(10)
        for phrase in (
            "every expected check `success`",
            "`BMAD FR/NFR Review Gate` status `success`",
            "zero unresolved applicable threads",
            "never calls a merge endpoint",
            "never enables auto-merge",
            "never dispatches a workflow",
        ):
            self.assertIn(phrase, step)
        text = _text()
        self.assertNotRegex(
            text, r"(?i)gh pr merge|/merge\b|enablePullRequestAutoMerge"
        )
        self.assertNotRegex(text, r"gh api[^\n]*(-X|--method) *(PUT|DELETE|PATCH)")
        self.assertNotRegex(text, r"gh api[^\n]*dispatches")

    def test_thread_resolution_is_the_only_review_thread_mutation(self) -> None:
        self.assertIn("only review-thread mutation", _step(5))
        self.assertNotIn("only GraphQL mutation", _flat())
        mutations = re.findall(r"mutation\(.*?\)\{(\w+)", _text())
        self.assertEqual(mutations, ["resolveReviewThread"])

    def test_state_comment_sync_uses_trusted_form(self) -> None:
        self.assertIn("state_comment", set(HELPER.findall(_text())))
        self.assertRegex(
            _step(11),
            r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/state_comment\.py" '
            r"sync --ledger LEDGER --repo OWNER/REPO --allow-network",
        )

    def test_gate_call_passes_iteration_and_per_attempt_log(self) -> None:
        text = _text()
        self.assertIn("--iteration I --max-iterations 3", text)
        self.assertIn("finish-fr-nfr-I.log", text)
        self.assertNotIn("finish-fr-nfr.log", text)

    def test_graphql_text_is_byte_identical_to_the_allowlist(self) -> None:
        import sys

        sys.path.insert(0, str(PLUGIN / "scripts"))
        import allowlist

        text = re.sub(r"\\\n\s*", "", _text())
        calls = [
            line.strip()
            for line in text.splitlines()
            if line.strip().startswith("gh api graphql")
        ]
        self.assertEqual(
            calls,
            [
                "gh api graphql --paginate -f owner=OWNER -f name=REPO -F number=N "
                f"-f query='{allowlist.GRAPHQL_READ}'",
                "gh api graphql -f threadId=THREAD_ID "
                f"-f query='{allowlist.GRAPHQL_RESOLVE}'",
            ],
        )

    def test_reply_id_and_repository_checks_have_their_fields(self) -> None:
        step = _step(5)
        self.assertIn("nodes{databaseId author{login}", _raw_step(5))
        self.assertIn("COMMENT_ID is the `databaseId`", step)
        self.assertIn("`nameWithOwner` and `number` of the response", step)
        self.assertIn(
            "resolves only thread ids that came from the read of this same run", step
        )

    def test_thread_comment_pagination_rule(self) -> None:
        text = _text()
        self.assertIn("comments(first:20){pageInfo{hasNextPage}", text)
        self.assertIn("comments.pageInfo.hasNextPage", text)

    def test_every_gh_call_is_on_the_allowlist(self) -> None:
        text = re.sub(r"\\\n\s*", "", _text())
        blocks = re.findall(r"```\w*\n(.*?)```", text, flags=re.S)
        calls = [
            line.strip()
            for block in blocks
            for line in block.splitlines()
            if line.strip().startswith("gh ")
        ]
        self.assertEqual(len(calls), 9)
        allowed = (
            re.compile(
                r'gh api --paginate "repos/OWNER/REPO/commits/HEAD_SHA/'
                r'(check-runs|status)"$'
            ),
            re.compile(r"gh api graphql --paginate .*-f query='query\(.*reviewThreads"),
            re.compile(
                r"gh api graphql -f threadId=THREAD_ID .*"
                r"mutation\(\$threadId:ID!\)\{resolveReviewThread\("
            ),
            re.compile(r"gh pr ready N --repo OWNER/REPO$"),
            re.compile(r"gh pr ready PLATFORM_N --repo PLATFORM_OWNER/PLATFORM_REPO$"),
            re.compile(r"gh pr create --draft --repo PLATFORM_OWNER/PLATFORM_REPO "),
            re.compile(r'gh api "repos/OWNER/REPO/pulls/N" --jq \.body > '),
            re.compile(r"gh pr create --draft --repo PLATFORM_OWNER/PLATFORM_REPO "),
            re.compile(
                r'gh api "repos/PLATFORM_OWNER/PLATFORM_REPO/commits/'
                r'PLATFORM_HEAD_SHA/status"$'
            ),
        )
        endpoints = [c for c in calls if "commits/HEAD_SHA/" in c]
        self.assertEqual(
            sorted(c.rsplit("/", 1)[1].rstrip('"') for c in endpoints),
            ["check-runs", "status"],
        )
        for call in calls:
            self.assertTrue(any(a.match(call) for a in allowed), call)
            self.assertNotRegex(call, r"(?i)merge|dispatch|auto-merge|-X |--method")

    def test_the_branch_head_read_is_pinned_and_blocks_on_unsafe_names(self) -> None:
        step = _step(9)
        form = 'gh api "repos/PLATFORM_OWNER/PLATFORM_REPO/commits/BRANCH"'
        self.assertEqual(step.count(form), 1)
        self.assertRegex(
            step,
            r"Validate `BRANCH` before the `gh api` call below: when it contains "
            r"`#`, `\?`, `%` or a space, the stage ends `BLOCKED` and makes no call",
        )

    def test_checks_read_with_pagination(self) -> None:
        raw = _raw_step(3)
        self.assertIn("gh api --paginate", raw)
        self.assertIn("check-runs", raw)
        self.assertIn("in the background", _step(3))
        self.assertIn("target/do-sdlc/logs/", _step(3))


class ReviewGate(unittest.TestCase):
    """The shared review gate is a blocking prerequisite of the ready mark."""

    CHECK = (
        'review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/'
        '$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"'
    )

    def test_the_gate_check_runs_through_the_trusted_interpreter(self) -> None:
        raw = _raw_step(10)
        self.assertIn(
            '"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/skills/review-gate/scripts/'
            + self.CHECK,
            raw,
        )
        self.assertIn("render --record", raw)
        self.assertTrue(
            (
                PLUGIN / "skills" / "review-gate" / "scripts" / "review_gate_check.py"
            ).is_file()
        )

    def test_the_gate_runs_after_the_last_push_and_before_ready(self) -> None:
        raw = _raw_step(10)
        self.assertLess(raw.index("review_gate_check.py"), raw.index("gh pr ready"))
        step = _step(10)
        self.assertIn("the review gate passing on this same SHA", step)
        self.assertIn("last check before the ready mark", step)
        self.assertIn("after the last code change is pushed", step)
        self.assertLess(
            step.index("review gate is the last check"), step.index("Only then mark it")
        )

    def test_a_failing_gate_blocks_loops_through_the_implementer_and_escalates(
        self,
    ) -> None:
        step = _step(10)
        self.assertIn(
            "A non-zero exit is BLOCKED and the pull request stays a draft", step
        )
        self.assertIn("`platform-implementer` agent", step)
        self.assertIn("A new push invalidates the gate", step)
        self.assertIn("return to step 3", step)
        self.assertIn("stage key `review-gate` (five rounds, never reset", step)
        self.assertIn("The fifth failing round ends the run `ESCALATED`", step)
        self.assertIn("Never edit the record", step)

    def test_the_table_goes_into_the_pull_request_body_and_the_summary(self) -> None:
        step = _step(10)
        self.assertIn("`## Review gate`", step)
        self.assertIn("target/do-sdlc/pr-body.md", step)
        self.assertIn("the soak note is still in it", step)
        self.assertIn("`review-gate n/5`", _step(11))

    def test_the_inputs_name_the_skill_the_lens_map_and_the_six_roles(self) -> None:
        inputs = _section("Inputs")
        self.assertIn("review-gate/SKILL.md", inputs)
        self.assertIn("plugin-lenses.md", inputs)
        self.assertIn("`gate-*-reviewer`", inputs)

    def test_the_exit_string_is_unchanged_and_the_gate_is_named_beside_it(self) -> None:
        text = _flat()
        self.assertEqual(text.count(EXIT), 3)
        self.assertIn("The exit string is not the whole bar", text)
        self.assertIn("No pull request is marked ready and no `SUCCESS` record", text)


class PlatformAndHandoff(unittest.TestCase):
    def test_ladder_reruns_on_the_published_body(self) -> None:
        raw = _raw_step(8)
        step = _step(8)
        self.assertIn('gh api "repos/OWNER/REPO/pulls/N" --jq .body', raw)
        self.assertIn("ladder --base BASE_FLAG_FILE --head HEAD_FLAG_FILE", raw)
        self.assertIn("--flag K --rules .claude/devops-sdlc.yml", raw)
        self.assertIn("--pr-body target/do-sdlc/published-body.md", raw)
        self.assertIn("the same set that G8 checks", step)
        self.assertIn("loops back like any QA failure", step)
        self.assertIn("never reaches ready", step)
        self.assertIn("Before marking the service pull request ready", step)

    def test_ready_requires_the_ladder_and_platform_pr(self) -> None:
        step = _step(10)
        self.assertIn("flag ladder check of step 8", step)
        self.assertIn("platform pull request of step 9", step)

    def test_platform_pr_is_a_draft_with_bundle_and_no_release_write(self) -> None:
        raw = _raw_step(9)
        step = _step(9)
        self.assertIn("gh pr create --draft", raw)
        self.assertIn("`Bundle: specs/<N>-<slug>`", step)
        self.assertIn("lint-deploy-diff --opener agent", step)
        self.assertIn("contract_check.py", raw)
        self.assertIn("--opener agent", raw)
        self.assertIn("`deploy/chart/release.yaml`", step)
        self.assertIn("`deploy/prod`", step)
        self.assertIn("never writes the release file", step)
        self.assertIn("leaves the merge to a maintainer or the org GitHub App", step)
        self.assertIn("from the agent identity", step)

    def test_both_statuses_gate_ready_and_loop_on_c_or_a(self) -> None:
        step = _step(9)
        self.assertIn("`BMAD FR/NFR Review Gate`", step)
        self.assertIn("`devops-sdlc/static-gates`", step)
        self.assertIn("only when both are `success`", step)
        self.assertIn("never reported mergeable", step)
        self.assertIn("counter C", step)
        self.assertIn("counter A", step)
        self.assertIn("Do not wait for the service pull request to merge", step)

    def test_app_authored_pull_requests_are_read_only(self) -> None:
        step = _step(9)
        self.assertIn("only inspected", step)
        self.assertIn("never edit, merge, dispatch or comment", step)

    def test_handoff_is_success_with_the_degrade_note(self) -> None:
        step = _step(11)
        note = (
            "handoff: service PR <link> ready; the release PR and the promotion "
            "to prod are owned by the org GitHub App; not performed by this worker"
        )
        self.assertIn(f"`{note}`", step)
        self.assertIn("contract_check", set(HELPER.findall(_text())))
        self.assertIn("flag_files", set(HELPER.findall(_text())))

    def test_empty_base_flag_file_when_absent_at_base(self) -> None:
        raw = _raw_step(8)
        self.assertIn(
            "git rev-parse --verify --quiet BASE^{commit} >/dev/null\n"
            "   if git cat-file -e BASE:P; then git show BASE:P > BASE_FLAG_FILE;"
            " else : > BASE_FLAG_FILE; fi",
            raw,
        )
        self.assertNotIn("2>/dev/null &&", raw)
        self.assertIn(
            "non-zero exit of the first command ends the stage `BLOCKED`", _step(8)
        )
        step = _step(8)
        self.assertIn(
            "non-zero exit of `git show BASE:P > BASE_FLAG_FILE` also ends the stage"
            " `BLOCKED`",
            step,
        )
        self.assertIn("write an empty one when the path is absent at the base", step)
        self.assertIn(
            "a base ref that does not resolve or is not fetched is BLOCKED", step
        )
        self.assertIn("Exit 2 of the helper (unreadable input) is BLOCKED", step)
        self.assertIn("whose definition differs", step)

    def test_foreign_platform_repo_is_a_maintainer_hand_off(self) -> None:
        step = _step(9)
        self.assertIn("When `platform_repo` differs from `project.repo`", step)
        self.assertIn("makes one R request asking the maintainer to open", step)
        self.assertIn("mark it ready once both statuses below are `success`", step)
        self.assertIn("only reads those statuses with a GET", step)
        self.assertIn("Counters C and A do not apply to a foreign platform", step)
        self.assertIn("When `platform_repo` equals `project.repo`, open", step)
        self.assertIn("marked by this command or by the maintainer", _step(10))

    def test_platform_ready_call_and_diff_source(self) -> None:
        raw = _raw_step(9)
        self.assertIn("gh pr ready PLATFORM_N --repo PLATFORM_OWNER/PLATFORM_REPO", raw)
        self.assertIn("diff BASE...HEAD > target/do-sdlc/platform.diff", raw)

    def test_platform_checkout_is_verified_before_the_diff(self) -> None:
        raw = _raw_step(9)
        verify = "Verify the checkout before the diff reads it."
        self.assertIn(verify, raw)
        self.assertLess(
            raw.index(verify),
            raw.index("diff BASE...HEAD > target/do-sdlc/platform.diff"),
        )
        self.assertIn(
            "git -C PLATFORM_CHECKOUT rev-parse HEAD` must print the head SHA", raw
        )
        self.assertIn("rev-parse --verify BASE^{commit}", raw)
        self.assertIn("rev-parse --verify HEAD^{commit}", raw)
        self.assertIn(
            "ends `BLOCKED` and asks the maintainer to update the checkout",
            " ".join(raw.split()),
        )

    def test_success_is_reported_only_in_the_last_step(self) -> None:
        self.assertNotIn("ends `SUCCESS`", _step(9).split(" 10. Re-query")[0])
        step = _step(11)
        self.assertIn("ends `SUCCESS` with the degrade note", step)
        self.assertIn("never `ESCALATED`", step)
        self.assertLess(step.index("ends `SUCCESS`"), step.index("state_comment"))

    def test_result_record_carries_components_and_mcp(self) -> None:
        raw = _raw_step(11)
        self.assertRegex(
            raw,
            r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/result_record\.py" '
            r"render --components IDS --mcp-log target/do-sdlc/mcp-calls\.jsonl",
        )
        self.assertIn("extensions.devops-sdlc.components", _step(11))
        self.assertIn("result_record", set(HELPER.findall(_text())))


class PreflightAndPostMerge(unittest.TestCase):
    def test_preflight_runs_first_and_escalates(self) -> None:
        raw = _raw_step(12).split("\n13. ")[0]
        step = re.sub(r"\s+", " ", raw)
        for name in ('devops_k8s.py" preflight', 'companion_check.py" verify'):
            self.assertIn(name, raw)
        self.assertIn('mcp_guard.py" verify', raw)
        self.assertLess(raw.index("preflight --repo"), raw.index("companion_check"))
        self.assertIn("A failed preflight", step)
        self.assertIn("ends the run `ESCALATED`", step)
        self.assertIn("opens no platform pull request", step)
        self.assertIn("reads nothing from the main cluster", step)
        self.assertIn("Run the preflight of step 12 first", _step(9))
        self.assertIn("`extensions.devops-sdlc.components` and `mcp`", step)

    def test_counter_w_budget(self) -> None:
        raw = _raw_step(13).split("\n14. ")[0]
        step = re.sub(r"\s+", " ", raw)
        self.assertIn("`wait.interval_seconds` of the profile (default 600)", step)
        self.assertIn("at most `wait.polls` times (default 6)", step)
        self.assertIn("60 minutes", step)
        self.assertIn("in the background", step)
        self.assertIn("never reset", step.replace("W is never reset", "never reset"))
        self.assertIn(
            "end the run `ESCALATED`, stage `finish-pr`, owner the maintainer", step
        )

    def test_post_merge_verification_is_read_only_under_counter_p(self) -> None:
        raw = _raw_step(14).split("\n15. ")[0]
        step = re.sub(r"\s+", " ", raw)
        self.assertIn("`verification.post_merge: true`", step)
        self.assertIn("`vilna.io/source-sha` equal to the merged commit", step)
        for call in ("argocd app get", "kubectl get rollout", 'observe.py" query'):
            self.assertIn(call, raw)
        self.assertIn("one P attempt (3)", step)
        self.assertIn("An unhealthy Rollout", step)
        self.assertIn("ends the run `ESCALATED` with owner the maintainer", step)
        self.assertNotRegex(raw, r"argocd app sync|kubectl (apply|patch|delete|edit)")
        self.assertIn("10 minutes", step)
        self.assertIn("`contexts.main`", step)
        self.assertIn("get application SERVICE-ENV -n ARGOCD_NAMESPACE", raw)
        for line in raw.splitlines():
            if re.search(r"\b(kubectl|argocd)\b", line) and line.lstrip()[:1] in '"':
                self.assertIn('devops_k8s.py" tool --repo .', line)
                self.assertIn("--context CONTEXT --", line)

    def test_preflight_covers_the_platform_checkout(self) -> None:
        self.assertIn("preflight --repo . --checkout PLATFORM_CHECKOUT", _raw_step(12))
        self.assertIn("Execution order", _section("Procedure"))

    def test_degrade_note_keeps_success(self) -> None:
        step = re.sub(r"\s+", " ", _raw_step(15))
        note = (
            "post-merge verification not run: pending release, owned by the team lead"
        )
        self.assertIn(f"`{note}`", step)
        self.assertIn("`verification.post_merge` false", step)
        self.assertIn("do not escalate", step)
        self.assertIn("absent with no `contexts.main` entry", step)
        self.assertIn("absent with a main context means true", step)
        self.assertIn("keeps its `SUCCESS` result", step)

    def test_guard_lists_w_and_p(self) -> None:
        guard = re.sub(r"\s+", " ", _section("Iteration guard"))
        self.assertIn("W (6) and P (3)", guard)
        for helper in ("devops_k8s", "companion_check", "mcp_guard", "observe"):
            self.assertIn(helper, set(HELPER.findall(_text())))


if __name__ == "__main__":
    unittest.main()
