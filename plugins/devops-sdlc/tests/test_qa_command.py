"""Story 5.14: the rewritten do-sdlc-qa command (FR-19, FR-20, FR-27, FR-2, NFR-5)."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import qa_gates  # noqa: E402

COMMAND = PLUGIN / "commands" / "do-sdlc-qa.md"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
EXIT = "QA verdict PASS with every gate passed"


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


def _commands(number: int) -> list[str]:
    """The fenced helper command lines of a step."""
    blocks = re.findall(r"```bash\n(.*?)```", _raw_step(number), flags=re.S)
    return [x.strip() for x in blocks]


def _gate_command(number: int) -> str:
    """The fenced command line of a step that runs the gate runner."""
    return next(c for c in _commands(number) if "qa_gates.py" in c)


def _help(*argv: str) -> str:
    proc = subprocess.run(
        [sys.executable, "-I", str(PLUGIN / "scripts" / "qa_gates.py"), *argv, "-h"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout


class Shape(unittest.TestCase):
    def test_frontmatter_has_no_write_or_edit(self) -> None:
        head = _text().split("---")[1]
        match = re.search(r"allowed-tools: \[(.*)\]", head)
        self.assertIsNotNone(match)
        tools = re.findall(r'"(\w+)"', match.group(1))
        self.assertEqual(tools, ["Bash", "Read", "Glob", "Grep", "Task"])

    def test_sections_guard_and_escalation(self) -> None:
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        block = _section("Failure escalation")
        self.assertIn(f"exit_condition: {EXIT}", block)
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)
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
        self.assertTrue({"qa_gates", "component_catalog"} <= names)
        for name in names:
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file(), name)
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")
        self.assertNotRegex(_text(), r"(?m)^\s*(python3?|\./)\S*\s")

    def test_prose_rules(self) -> None:
        text = _text()
        self.assertNotRegex(text, r"(?i)\b(sonnet|opus|haiku|gpt|gemini)\b")
        self.assertNotRegex(text, r"(?i)subagent|sub-agent|main agent|Agent tool")
        self.assertNotRegex(text, r"(?i)\borchestrator\b")
        self.assertNotRegex(text, r"--no-verify")


class Gates(unittest.TestCase):
    def test_static_runtime_and_report_run_in_the_background_with_logs(self) -> None:
        for number, mode in ((3, "static"), (4, "runtime")):
            step = _step(number)
            self.assertIn("in the background", step)
            self.assertIn("target/do-sdlc/logs/", step)
            line = _gate_command(number)
            self.assertIn(f'qa_gates.py" {mode} ', line)
            self.assertRegex(line, r"> target/do-sdlc/logs/qa-\w+\.log 2>&1$")
        self.assertIn('qa_gates.py" report ', _step(6))

    def test_g8_passes_the_pr_body_to_the_ladder(self) -> None:
        step = _step(3)
        line = _gate_command(3)
        self.assertIn("--pr-body target/do-sdlc/pr-body.md", line)
        self.assertIn("--base-flags", line)
        self.assertIn("flag_files.py ladder --pr-body", step)
        self.assertIn("--pr-body", _help("static"))
        self.assertIn("--base-flags", _help("static"))

    def test_base_flags_directory_is_built_before_static_runs(self) -> None:
        raw = _raw_step(3)
        build = raw.index("git show BASE:P > target/do-sdlc/base-flags/P")
        self.assertIn("mkdir -p target/do-sdlc/base-flags/", raw)
        self.assertLess(build, raw.index('qa_gates.py" static'))
        self.assertIn("new file", _step(3))

    def test_runtime_exit_codes_and_conditional_drill_inputs(self) -> None:
        runtime = _step(4)
        self.assertIn("exit 0, 1 or 2", runtime)
        self.assertNotIn("0, 1, 2 and 3", runtime)
        conditional = _step(5)
        for option in ("--records", "--cluster", "--now", "--phase"):
            self.assertIn(option, conditional)
            self.assertIn(option, _help("conditional"))
        self.assertIn("drill evidence missing", conditional)

    def test_conditional_additions_are_documented_options_of_the_runner(self) -> None:
        static = _step(3)
        self.assertIn(
            "Pass `--sizes <sizing plan>` when a sizing path is touched", static
        )
        self.assertIn("--sizes", _help("static"))
        base = _gate_command(5)
        for option in ("--records", "--cluster", "--now", "--phase"):
            self.assertNotIn(option, base)
            self.assertIn(option, _step(5))
            self.assertIn(option, _help("conditional"))
        for option in re.findall(r"(?<= )(--[a-z-]+)", base):
            self.assertIn(option, _help("conditional"))

    def test_options_used_exist_in_the_runner(self) -> None:
        for number, mode in ((3, "static"), (4, "runtime"), (5, "conditional")):
            line = _gate_command(number)
            options = re.findall(r"(?<= )(--[a-z-]+)", line)
            self.assertTrue(options)
            doc = _help(mode)
            for option in options:
                self.assertIn(option, doc, f"{mode} {option}")
        report = _help("report")
        for line in (_commands(6)[0], _commands(7)[0]):
            for option in re.findall(r"(?<= )(--[a-z-]+)", line):
                self.assertIn(option, report)

    def test_evidence_table_names_every_gate_row(self) -> None:
        step = _step(6)
        self.assertIn("G1 to G8, R1 to R4 and RS", step)
        rows = (*qa_gates.STATIC_GATES, *qa_gates.RUNTIME_GATES, "RS")
        self.assertEqual(rows[0], "G1")
        self.assertEqual(rows[7], "G8")
        self.assertEqual(rows[8:], ("R1", "R2", "R3", "R4", "RS"))
        self.assertIn("never passes a gate", step)

    def test_runtime_only_after_static_passed(self) -> None:
        self.assertIn("Never start the runtime gates", _step(3))
        self.assertIn("upstream gate failed", _step(3))
        self.assertIn("When every static gate passed", _step(4))

    def test_conditional_gates_follow_the_selection(self) -> None:
        step = _step(2)
        self.assertIn('component_catalog.py" select --diff BASE..HEAD >', step)
        self.assertIn("target/do-sdlc/qa/selection.json", step)
        cond = _step(5)
        for gate in ("G7-host", "R5", "R5-cluster", "R6", "R7", "DE"):
            self.assertIn(gate, cond)
        self.assertIn("required gate `not run`", cond)
        self.assertIn("--selection target/do-sdlc/qa/selection.json", _step(6))


class FixStory(unittest.TestCase):
    def test_fix_story_is_appended_by_the_script_and_committed_alone(self) -> None:
        step = _step(7)
        line = _commands(7)[0]
        self.assertIn('qa_gates.py" report', line)
        self.assertIn("--append specs/<N>-<slug>/epics.md", line)
        self.assertIn("through `Bash`", step)
        self.assertIn("no `Write` or `Edit`", step)
        self.assertIn("commit only the changed file", step)
        self.assertIn("git add specs/<N>-<slug>/epics.md", step)
        self.assertIn('"docs(#<issue>): add QA fix story <n>"', step)
        self.assertIn("git hooks are never bypassed", step)
        self.assertIn("--append", _help("report"))

    def test_no_other_writer_in_the_command(self) -> None:
        text = _text()
        self.assertNotRegex(text, r"gh api[^\n]*(-X|--method) *(POST|PUT|PATCH|DELETE)")
        redirects = re.findall(
            r"> (\S+)", "\n".join(sum((_commands(n) for n in range(1, 9)), []))
        )
        for target in redirects:
            if target != "&1":
                self.assertTrue(target.startswith("target/do-sdlc/"), target)


if __name__ == "__main__":
    unittest.main()
