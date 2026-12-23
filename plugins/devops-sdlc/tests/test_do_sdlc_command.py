"""Story 5.18: the team lead command and the sdlc-orchestrator agent."""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
COMMANDS = PLUGIN / "commands"
COMMAND = COMMANDS / "do-sdlc.md"
AGENT = PLUGIN / "agents" / "sdlc-orchestrator.md"
LOOP = PLUGIN / "docs" / "sdlc-loop.md"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
EXIT = "result record posted with status SUCCESS or ESCALATED"
STAGE_COMMANDS = (
    "do-sdlc-issue",
    "do-sdlc-plan",
    "do-sdlc-implement",
    "do-sdlc-review",
    "do-sdlc-qa",
    "do-sdlc-finish-pr",
)
EXIT_LINE = re.compile(r"[Tt]he exit string is `([^`]+)`")
EXIT_HEAD = re.compile(r"is `([^`]+)`\.\n", re.S)
SETUP_EXIT = "profile valid and governance block present"
BRANCH_EXIT = "branch checked out from the default branch"
POST = (
    "post --profile .claude/devops-sdlc.yml --base <PR base SHA> --head <head SHA> "
    "--issue N [--pr M] [--mcp-log target/do-sdlc/mcp-calls.jsonl] "
    "target/do-sdlc/result/<N>-<slug>.json"
)
FORBIDDEN = re.compile(
    r"subagent|sub-agent|main agent|Agent tool|branch main|origin/main",
    re.I,
)


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(path: pathlib.Path) -> str:
    return re.sub(r"\s+", " ", _read(path))


def _frontmatter(path: pathlib.Path) -> dict[str, str]:
    head = _read(path).split("---")[1]
    return dict(line.split(": ", 1) for line in head.strip().splitlines())


def _stage_exits() -> dict[str, str]:
    """The exit string each stage command states for itself."""
    found = {}
    for name in STAGE_COMMANDS:
        text = _flat(COMMANDS / f"{name}.md")
        found[name] = EXIT_LINE.search(text).group(1)
    return found


def _table_exits(path: pathlib.Path) -> list[str]:
    """Every backticked cell in the last column of the stage table."""
    rows = [
        line
        for line in _read(path).splitlines()
        if re.match(r"\s*\| (\d|result)", line)
    ]
    return [re.findall(r"`([^`]+)`\s*\|\s*$", row)[0] for row in rows]


class Shape(unittest.TestCase):
    def test_command_frontmatter_and_spine(self) -> None:
        meta = _frontmatter(COMMAND)
        self.assertEqual(meta["argument-hint"], '"[issue-URL | issue-number]"')
        tools = re.findall(r'"(\w+)"', meta["allowed-tools"])
        self.assertEqual(tools, ["Bash", "Read", "Glob", "Grep", "Task"])
        self.assertEqual(re.findall(r"^## (.+)$", _read(COMMAND), flags=re.M), H2S)

    def test_stage_zero_guard_checks_the_repository_and_the_setup_result(self) -> None:
        text = _flat(COMMAND)
        self.assertIn("it must equal `project.repo` of the validated profile", text)
        self.assertIn("before `resume` or any `sync` runs", text)
        self.assertIn("naming stage 0", text)
        self.assertIn("run /do-sdlc-setup on the d", text)

    def test_guard_and_escalation_block(self) -> None:
        text = _read(COMMAND)
        self.assertIn("MAX_ITERATIONS=5", text)
        block = text.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        fields = re.findall(r"^(\w+):", block, flags=re.M)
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
        self.assertIn(f"exit_condition: {EXIT}", block)
        self.assertIn("status: NOT MET", block)


class ExitStrings(unittest.TestCase):
    def test_each_stage_exit_is_byte_identical_in_three_places(self) -> None:
        exits = _stage_exits()
        expected = [SETUP_EXIT, exits["do-sdlc-issue"], BRANCH_EXIT]
        expected += [exits[n] for n in STAGE_COMMANDS[1:]] + [EXIT]
        self.assertEqual(_table_exits(COMMAND), expected)
        self.assertEqual(_table_exits(LOOP), expected)
        setup = _flat(COMMANDS / "do-sdlc-setup.md")
        self.assertEqual(EXIT_LINE.search(setup).group(1), SETUP_EXIT)

    def test_own_exit_string_is_stated_in_the_command_and_the_loop_doc(self) -> None:
        self.assertIn(f"is `{EXIT}`", _flat(COMMAND))
        self.assertIn(f"`{EXIT}`", _flat(LOOP))
        self.assertEqual(_flat(COMMAND).count(f"`{EXIT}`"), 3)


class Behavior(unittest.TestCase):
    def test_issue_only_input_is_refused_with_a_message(self) -> None:
        text = _flat(COMMAND)
        self.assertIn("issue URL or an issue number", text)
        self.assertIn("do-sdlc takes an issue URL or an issue number only", text)
        self.assertIn("task text", text.lower())

    def test_reader_block_and_profile_validation_come_first(self) -> None:
        procedure = _read(COMMAND).split("## Procedure")[1]
        step1 = procedure.split("\n2. ")[0]
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("status: VERIFIED", step1)
        self.assertLess(step1.index("VERIFIED"), step1.index("validate_profile.py"))
        self.assertIn("run /do-sdlc-setup on the default branch", step1)

    def test_every_stage_file_is_followed_in_order(self) -> None:
        text = _read(COMMAND)
        positions = [
            text.index(f"{name}.md") for name in ("do-sdlc-setup",) + STAGE_COMMANDS
        ]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("state_comment.py", text)
        self.assertIn("sync --ledger", text)

    def test_result_record_post_forms(self) -> None:
        text = _read(COMMAND)
        self.assertIn(POST, _flat(COMMAND))
        self.assertIn("validates the record first", _flat(COMMAND))
        bare = re.findall(r"post --repo [^\n]*", text)
        self.assertEqual(len(bare), 1)
        self.assertIn("[--mcp-log target/do-sdlc/mcp-calls.jsonl]", bare[0])
        for flag in ("--profile", "--base", "--head"):
            self.assertNotIn(flag, bare[0])
        self.assertIn("without `--profile`, `--base` and `--head`", text)

    def test_resume_timeout_and_setup_failure(self) -> None:
        text = _flat(COMMAND)
        self.assertIn("Resume at `RESUME_STAGE` with the counters unchanged", text)
        self.assertIn(
            "creating no duplicate branch, pull request, issue or comment", text
        )
        self.assertIn("changes nothing", text)
        self.assertIn("4 hours", text)
        self.assertIn("`ESCALATED` record of step 5, naming that stage", text)
        self.assertIn("setup-failure path", text)

    def test_governance_block_is_checked_in_step_one(self) -> None:
        step1 = _read(COMMAND).split("## Procedure")[1].split("\n2. ")[0]
        self.assertIn("inject_governance.py", step1)
        self.assertIn("--root . --check", step1)
        self.assertIn("devops-sdlc:begin", step1)

    def test_render_block_carries_the_extension_flags(self) -> None:
        text = _read(COMMAND)
        render = re.findall(r"result_record\.py\" render [^\n\\]*(?:\\\n[^\n]*)?", text)
        self.assertEqual(len(render), 1)
        flat = " ".join(render[0].replace("\\\n", " ").split())
        for flag in ("--components", "--mcp-log", "--best-practices"):
            self.assertIn(flag, flat)
        for optional in (
            "[--components <ids>]",
            "[--mcp-log target/do-sdlc/mcp-calls.jsonl]",
            '[--best-practices "<line>"]',
        ):
            self.assertIn(optional, _read(COMMAND))
        posts = re.findall(r'result_record\.py" post [^\n]*', text)
        self.assertEqual(len(posts), 2)
        for post in posts:
            self.assertIn("[--mcp-log target/do-sdlc/mcp-calls.jsonl]", post)
        self.assertIn("every `post` form below repeats the flag", _flat(COMMAND))
        self.assertIn("--mcp-log", _flat(LOOP))
        self.assertIn(
            "upsert form of step 3", _flat(COMMAND).split("A run older than 4 hours")[1]
        )

    def test_render_then_post_follows_the_command_flags(self) -> None:
        import contextlib
        import io
        import json
        import tempfile

        sys.path.insert(0, str(PLUGIN / "scripts"))
        sys.path.insert(0, str(PLUGIN / "tests"))
        try:
            import result_record
            from test_result_record import FakeGithub, load
        finally:
            sys.path.remove(str(PLUGIN / "scripts"))
            sys.path.remove(str(PLUGIN / "tests"))
        facts = load("valid-escalated-setup-failure.json")
        for key in ("schema_version", "pr", "evidence", "degrade_notes"):
            facts.pop(key, None)
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            log = root / "mcp-calls.jsonl"
            log.write_text("", encoding="utf-8")
            facts_path = root / "facts.json"
            facts_path.write_text(json.dumps(facts), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = result_record.main(
                    ["render", str(facts_path), "--mcp-log", str(log)]
                )
            self.assertEqual(code, 0)
            record_path = root / "record.json"
            record_path.write_text(out.getvalue(), encoding="utf-8")
            github = FakeGithub()
            base = ["post", "--repo", "o/r", "--issue", "31", "--allow-network"]
            with contextlib.redirect_stderr(io.StringIO()):
                refused = result_record.main([*base, str(record_path)], runner=github)
            self.assertEqual(refused, 1)
            with contextlib.redirect_stdout(io.StringIO()):
                posted = result_record.main(
                    [*base, "--mcp-log", str(log), str(record_path)], runner=github
                )
            self.assertEqual(posted, 0)
            self.assertEqual(len(github.comments[31]), 1)

    def test_ledger_states_written_by_the_command_are_accepted(self) -> None:
        sys.path.insert(0, str(PLUGIN / "scripts"))
        try:
            import state_comment
        finally:
            sys.path.remove(str(PLUGIN / "scripts"))
        text = _read(COMMAND)
        written = re.findall(r"mark it `(\w+)` in the ledger", text)
        self.assertEqual(written, ["FAILED"])
        for state in written:
            self.assertIn(state, state_comment.RESULT_MAP)
        self.assertNotIn("stage `ESCALATED` in the ledger", text)

    def test_documented_ledger_forms_write_a_loadable_ledger(self) -> None:
        sys.path.insert(0, str(PLUGIN / "scripts"))
        try:
            import state_comment
        finally:
            sys.path.remove(str(PLUGIN / "scripts"))
        text = _read(COMMAND)
        blocks = re.findall(r"```bash\n(.*?)```", text, flags=re.S)
        init = next(b for b in blocks if "schema_version" in b)
        upsert = next(b for b in blocks if "jq --arg s" in b)
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            ledger = root / "target/do-sdlc/ledger/31-x.json"
            ledger.parent.mkdir(parents=True)

            def run(script: str, **env: str) -> None:
                script = script.replace("N-SLUG", "31-x").replace(" N ", " 31 ")
                subprocess.run(
                    ["bash", "-e", "-c", script],
                    cwd=root,
                    env={**os.environ, **env},
                    check=True,
                )

            run(init)
            self.assertEqual(state_comment.load_ledger(ledger)["stages"], [])
            run(init)
            sha = "3f2a9c1"
            for stage, state, iteration in (
                ("issue", "PASSED", "1"),
                ("plan", "IN_PROGRESS", "1"),
                ("plan", "FAILED", "2"),
            ):
                run(
                    upsert,
                    STAGE=stage,
                    STATE=state,
                    HEAD_SHA=sha,
                    ITER=iteration,
                )
            run(
                upsert,
                STAGE="finish-pr",
                STATE="BLOCKED",
                HEAD_SHA=sha,
                ITER="1",
                FINISH_COUNTERS='{"A":1,"B":0,"C":2,"W":0,"R":0,"P":0}',
            )
            loaded = state_comment.load_ledger(ledger)
            by_stage = {r["stage"]: r for r in loaded["stages"]}
            self.assertEqual(list(by_stage), ["issue", "plan", "finish-pr"])
            self.assertEqual(by_stage["plan"]["state"], "FAILED")
            self.assertEqual(by_stage["plan"]["iteration"], 2)
            self.assertEqual(loaded["counters"]["plan"], 2)
            self.assertEqual(loaded["counters"]["finish-pr"]["C"], 2)
            run(upsert, STAGE="finish-pr", STATE="FAILED", HEAD_SHA=sha, ITER="1")
            kept = state_comment.load_ledger(ledger)["counters"]["finish-pr"]
            self.assertEqual((kept["A"], kept["C"]), (1, 2))
            run(
                upsert,
                STAGE="finish-pr",
                STATE="FAILED",
                HEAD_SHA=sha,
                ITER="1",
                FINISH_COUNTERS='{"W":3}',
            )
            merged = state_comment.load_ledger(ledger)["counters"]["finish-pr"]
            self.assertEqual((merged["A"], merged["W"]), (1, 3))
            self.assertIn("ESCALATED", state_comment.render(loaded)[0])

    def test_resume_seeds_the_ledger_and_timeout_keeps_counters(self) -> None:
        flat = _flat(COMMAND)
        self.assertIn(
            "--cache target/do-sdlc/state/N-SLUG.json "
            "--seed-ledger target/do-sdlc/ledger/N-SLUG.json",
            flat,
        )
        self.assertIn("Create the empty ledger only when no comment exists", flat)
        self.assertIn(
            "A nonzero exit of `resume` is BLOCKED: report its message, "
            "start nothing and skip the empty-ledger step below; "
            "a held or stale `<ledger>.lock` is named in the message "
            "and is removed by the maintainer once no run is active.",
            flat,
        )
        step6 = flat.split(" 6. Timeout.")[1].split(" 7. Print")[0]
        self.assertIn("passes `FINISH_COUNTERS` again", step6)

    def test_escalated_facts_template_renders_and_is_linked(self) -> None:
        sys.path.insert(0, str(PLUGIN / "scripts"))
        try:
            import json

            import result_record
        finally:
            sys.path.remove(str(PLUGIN / "scripts"))
        doc = _read(PLUGIN / "docs" / "result-record.md")
        template = re.search(r"```json\n(\{\"status\": \"ESCALATED\".*?)```", doc, re.S)
        assert template is not None
        facts = json.loads(template.group(1))
        facts["head_sha"] = "3f2a9c1"
        record = result_record.render(facts)
        self.assertEqual(record["status"], "ESCALATED")
        self.assertIn("#facts-file-of-an-escalated-run", _read(COMMAND))

    def test_readme_describes_issue_only_input(self) -> None:
        readme = _read(PLUGIN / "README.md")
        self.assertNotIn("do-sdlc Add ownership", readme)
        self.assertIn("issue URL or number", readme)

    def test_timeout_only_records_the_six_mirrored_stages(self) -> None:
        sys.path.insert(0, str(PLUGIN / "scripts"))
        try:
            import state_comment
        finally:
            sys.path.remove(str(PLUGIN / "scripts"))
        step6 = _flat(COMMAND).split(" 6. Timeout.")[1].split(" 7. Print")[0]
        for stage in state_comment.STAGES:
            self.assertIn(f"`{stage}`", step6)
        self.assertIn("stage 0, in stage 1b or in the result step", step6)
        self.assertIn("`escalation.stage` of the `ESCALATED` record only", step6)

    def test_step_one_names_owner_repo_and_reader_failure(self) -> None:
        step1 = _flat(COMMAND).split(" 2. Record")[0]
        self.assertIn("git remote get-url origin", step1)
        self.assertIn("issue URL", step1)
        self.assertIn("does not return `VERIFIED` is `BLOCKED`", step1)
        self.assertIn("no record can be posted", step1)

    def test_qa_fix_story_is_written_by_the_script(self) -> None:
        text = _flat(COMMAND)
        self.assertIn("qa_gates.py", text)
        self.assertIn("--append specs/N-SLUG/epics.md", text)
        self.assertIn("docs(#<issue>): add QA fix story <n>", text)

    def test_loop_doc_covers_resume_record_and_budget(self) -> None:
        text = _flat(LOOP)
        for needle in (
            "`RESUME_STAGE`",
            "without `--profile`, `--base` and `--head`",
            "4 hours",
            "`MAX_ITERATIONS=5`",
            "extensions.devops-sdlc.components",
        ):
            self.assertIn(needle, text)


class Agent(unittest.TestCase):
    def test_frontmatter(self) -> None:
        meta = _frontmatter(AGENT)
        self.assertEqual(meta["name"], "sdlc-orchestrator")
        self.assertEqual(meta["model"], "opus")
        tools = meta["tools"].split(", ")
        self.assertEqual(tools, ["Read", "Glob", "Grep", "Bash", "Task"])
        self.assertNotIn("Write", tools)
        self.assertNotIn("Edit", tools)
        description = meta["description"].strip('"')
        self.assertTrue(description.startswith("Use when "))
        self.assertIn("team lead role", description)
        self.assertEqual(description.count(". "), 0)

    def test_dispatch_input_is_issue_only(self) -> None:
        text = _flat(AGENT)
        self.assertIn("an issue URL or an issue number and nothing else", text)
        self.assertIn("task text, a brief or a path is refused", text)
        self.assertTrue(
            _read(AGENT)
            .split("\n---\n", 1)[1]
            .lstrip()
            .startswith("# sdlc-orchestrator")
        )

    def test_iteration_discipline_states_five(self) -> None:
        self.assertIn("MAX_ITERATIONS=5", _read(AGENT))


class Hygiene(unittest.TestCase):
    def test_links_to_the_single_reader_block(self) -> None:
        for path in (COMMAND, AGENT):
            self.assertIn(
                "AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", _read(path)
            )

    def test_helpers_run_through_the_trusted_python_form(self) -> None:
        for path in (COMMAND, AGENT):
            text = _read(path)
            self.assertTrue(
                HELPER.search(text) or "scripts/<module>.py" in text, path.name
            )
            for module in HELPER.findall(text):
                self.assertTrue((PLUGIN / "scripts" / f"{module}.py").is_file(), module)
            for line in text.splitlines():
                if "python3" in line or "python " in line.replace("TRUSTED_PYTHON", ""):
                    self.assertRegex(line, r"never|Never|prohibit|no bare", path.name)

    def test_helper_subcommands_exist(self) -> None:
        for module, sub in (
            ("state_comment", "resume"),
            ("state_comment", "sync"),
            ("result_record", "render"),
            ("result_record", "post"),
            ("qa_gates", "report"),
        ):
            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(PLUGIN / "scripts" / f"{module}.py"),
                    sub,
                    "-h",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{module} {sub}")

    def test_no_forbidden_words_and_short_lines(self) -> None:
        for path in (COMMAND, AGENT, LOOP):
            for line in _read(path).splitlines():
                self.assertLessEqual(len(line), 400, path.name)
                if "orchestrator" in line.lower():
                    self.assertIn("sdlc-orchestrator", line.lower().replace("`", ""))
            self.assertIsNone(FORBIDDEN.search(_read(path)), path.name)

    def test_commit_literals_match_the_convention(self) -> None:
        sys.path.insert(0, str(PLUGIN / "tests"))
        try:
            from test_prompt_contracts import (
                COMMIT_LITERAL,
                COMMIT_PLACEHOLDER,
                COMMIT_TEMPLATE,
            )
        finally:
            sys.path.remove(str(PLUGIN / "tests"))
        literals = re.findall(r"`((?:\w+)\(#[^`]+)`", _read(COMMAND))
        self.assertTrue(literals)
        for literal in literals:
            with self.subTest(literal=literal):
                self.assertTrue(
                    literal == COMMIT_PLACEHOLDER
                    or COMMIT_LITERAL.match(literal)
                    or COMMIT_TEMPLATE.match(literal),
                    literal,
                )
        for bad in ("feat(#N): real subject", "feat(#3): ", "feat(#<issue>): real"):
            self.assertFalse(
                bad == COMMIT_PLACEHOLDER
                or COMMIT_LITERAL.match(bad)
                or COMMIT_TEMPLATE.match(bad),
                bad,
            )


if __name__ == "__main__":
    unittest.main()


class ReviewGateWiring(unittest.TestCase):
    """The team lead and the orchestrator agent require the gate before SUCCESS."""

    CHECK = (
        'review_gate_check.py" check --record "$(git rev-parse --git-dir)/review-gate/'
        '$(git rev-parse HEAD).json" --head "$(git rev-parse HEAD)"'
    )

    def test_the_result_step_runs_the_check_before_it_writes_the_facts(self) -> None:
        text = _read(COMMAND)
        step = re.split(r"(?m)^5\. ", text)[1].split("\n6. ")[0]
        self.assertIn(
            '"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/skills/review-gate/scripts/'
            + self.CHECK,
            step,
        )
        flat = re.sub(r"\s+", " ", step)
        self.assertLess(
            flat.index("review_gate_check.py"), flat.index("Write the facts")
        )
        self.assertIn("Never write `SUCCESS` for such a run", flat)
        self.assertIn("the gate `review-gate` with outcome `passed`", flat)
        self.assertIn("return to stage 6", flat)

    def test_success_needs_the_gate_in_the_command_and_the_loop_doc(self) -> None:
        flat = _flat(COMMAND)
        self.assertIn(
            "exit strings of stages 1 to 6 all held for that head and the review gate "
            "check exited 0 on it",
            flat,
        )
        self.assertIn("blocking prerequisite of a `SUCCESS` record", flat)
        self.assertIn("review-gate", _flat(LOOP))
        self.assertIn("`review-gate`", _flat(LOOP))
        self.assertIn("never reset", _flat(LOOP))

    def test_the_orchestrator_agent_requires_the_gate(self) -> None:
        flat = _flat(AGENT)
        self.assertIn("The review gate is required before the run may finish", flat)
        self.assertIn('review_gate_check.py" check --record', _read(AGENT))
        self.assertIn("a non-zero exit is BLOCKED, never `SUCCESS`", flat)
        self.assertIn("the fifth failing round ends the run `ESCALATED`", flat)
        self.assertIn("lists the gate `review-gate` as `passed`", flat)
        for role in (
            "gate-fr-nfr-reviewer",
            "gate-code-reviewer",
            "gate-security-reviewer",
            "gate-performance-reviewer",
            "gate-architecture-reviewer",
            "gate-qa-ops-reviewer",
        ):
            self.assertIn(role, flat)
