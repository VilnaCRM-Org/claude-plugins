"""Story 5.13: the rewritten do-sdlc-review command (FR-17, FR-18, FR-1, NFR-5)."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

COMMAND = PLUGIN / "commands" / "do-sdlc-review.md"
SKILLS = PLUGIN / "skills"
PROFILE = PLUGIN / "tests" / "fixtures" / "profiles" / "companions" / "valid.yml"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
EXIT = "review verdict PASS and the FR/NFR gate status is success on head"
ROW = re.compile(r"^\| (?P<skill>[^|]+) \| (?P<verdict>[^|]+) \| (?P<why>[^|]*) \|$")


def _text() -> str:
    return COMMAND.read_text(encoding="utf-8")


def _section(name: str) -> str:
    parts = re.split(r"^## ", _text(), flags=re.M)
    return next(p for p in parts if p.startswith(name + "\n"))


def _step(number: int) -> str:
    procedure = _section("Procedure")
    step = re.split(rf"(?m)^{number}\. ", procedure)[1].split("\n\n## ")[0]
    step = re.split(r"(?m)^\d+\. ", step)[0]
    return re.sub(r"\s+", " ", step)


def skill_folders() -> list[str]:
    return sorted(p.parent.name for p in SKILLS.glob("*/SKILL.md"))


def companion_rows() -> list[str]:
    code = subprocess.run(
        [
            sys.executable,
            "-I",
            str(PLUGIN / "scripts" / "companion_check.py"),
            "triage-rows",
            "--profile",
            str(PROFILE),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert code.returncode == 0, code.stderr
    return [x for x in code.stdout.splitlines() if x.strip()]


def check_triage(table: list[str], expected: list[str]) -> list[str]:
    """Apply the triage rules of step 2 to a printed table; return the refusals.

    ``expected`` names the folders and companions; each name needs exactly one row.
    """
    out: list[str] = []
    if len(table) != len(expected):
        out.append(f"row count {len(table)} differs from {len(expected)}")
    seen: list[str] = []
    for line in table:
        match = ROW.match(line)
        if match is None:
            out.append(f"malformed row: {line}")
            continue
        seen.append(match["skill"].strip())
        verdict, why = match["verdict"].strip(), match["why"].strip()
        if verdict == "EXECUTE" and why:
            continue
        if verdict == "NOT APPLICABLE" and why:
            continue
        out.append(f"bad verdict or empty evidence: {line}")
    for name in sorted(set(seen) | set(expected)):
        if seen.count(name) != expected.count(name):
            out.append(
                f"row identity {name}: {seen.count(name)} of {expected.count(name)}"
            )
    return out


class Shape(unittest.TestCase):
    def test_frontmatter_has_no_write_or_edit(self) -> None:
        head = _text().split("---")[1]
        match = re.search(r"allowed-tools: \[(.*)\]", head)
        self.assertIsNotNone(match)
        tools = re.findall(r'"(\w+)"', match.group(1))
        self.assertIn("Bash", tools)
        self.assertIn("Task", tools)
        self.assertNotIn("Write", tools)
        self.assertNotIn("Edit", tools)
        self.assertIn("[--model ID]", head)

    def test_sections_guard_and_escalation(self) -> None:
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        self.assertIn(f"`{EXIT}`", _text())
        block = _section("Failure escalation")
        self.assertIn(f"exit_condition: {EXIT}", block)
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])

    def test_reader_first_then_helpers_and_no_bare_python(self) -> None:
        step1 = _step(1)
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        found = HELPER.search(_section("Procedure"))
        self.assertEqual(found.group(1), "validate_profile")
        self.assertGreater(found.start(), step1.index("VERIFIED"))
        for name in set(HELPER.findall(_text())):
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file(), name)
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_prose_rules(self) -> None:
        text = _text()
        self.assertNotRegex(text, r"(?i)\b(sonnet|opus|haiku|gpt|gemini)\b")
        self.assertNotRegex(text, r"(?i)subagent|sub-agent|main agent|Agent tool")
        self.assertNotRegex(text, r"(?i)\borchestrator\b")
        self.assertNotRegex(_section("Procedure"), r"--no-verify")


class Selection(unittest.TestCase):
    def test_exit_string_is_the_architecture_string_everywhere(self) -> None:
        self.assertEqual(
            EXIT, "review verdict PASS and the FR/NFR gate status is success on head"
        )
        flat = re.sub(r"\s+", " ", _text())
        self.assertEqual(flat.count(EXIT), 3)
        self.assertIn("in `do-sdlc.md` and in `docs/sdlc-loop.md`", flat)
        self.assertNotIn("zero new findings", flat)

    def test_selection_reads_the_frozen_diff_and_writes_no_file(self) -> None:
        step = _step(3)
        self.assertIn('component_catalog.py" select --diff BASE..HEAD', step)
        self.assertIn('best_practice.py" select --diff BASE..HEAD', step)
        block = step.split("```")[1]
        self.assertEqual(block.count("TRUSTED_PYTHON"), 2)
        self.assertNotRegex(block, r"[>|]")
        for stale in ("PATHS", "D/best-practice", "--changes"):
            self.assertNotIn(stale, _text())

    def test_ledger_gap_is_named_as_a_plan_amendment(self) -> None:
        step = _step(5)
        self.assertIn("no helper writes a lens ledger", step)
        self.assertIn("plan amendment for the owner", step)


class Triage(unittest.TestCase):
    def _table(self, rows: list[str]) -> list[str]:
        rule = "a changed path matched the trigger"
        table = [f"| {name} | EXECUTE | {rule} |" for name in skill_folders()]
        return table + rows

    def test_row_count_equals_skill_count_from_the_folder_listing(self) -> None:
        self.assertGreaterEqual(len(skill_folders()), 31)
        table = self._table([])
        self.assertEqual(check_triage(table, skill_folders()), [])
        step = _step(2)
        for needle in (
            "one row for each folder of `skills/`",
            "never from a literal",
            "must equal the skill count plus the companion count",
            "`EXECUTE`",
            "`NOT APPLICABLE`",
            "Every verdict recorded, no silent skips",
            "companion_check.py",
            "triage-rows",
        ):
            self.assertIn(needle, step)

    def test_companion_rows_add_one_row_each(self) -> None:
        names = [r.split("|")[1].strip() for r in companion_rows()]
        self.assertEqual(len(names), 1)
        rows = [
            f"| {n} | NOT APPLICABLE | interactive only, not loaded |" for n in names
        ]
        table = self._table(rows)
        self.assertEqual(
            check_triage(table, skill_folders() + names),
            [],
        )

    def test_a_missing_row_or_a_bad_verdict_is_refused(self) -> None:
        table = self._table([])
        self.assertTrue(check_triage(table[1:], skill_folders()))
        bad = ["| x | EXECUTE | |", "| x | MAYBE | why |", "no table row"]
        refusals = check_triage(bad, ["x", "x", "no table row"])
        for line in bad:
            self.assertTrue(any(line in r for r in refusals), line)
        duplicate = [table[0], *table[:-1]]
        self.assertTrue(check_triage(duplicate, skill_folders()))
        unknown = [*table[:-1], "| not-a-skill | EXECUTE | why |"]
        self.assertTrue(check_triage(unknown, skill_folders()))
        silent = ["| skill | NOT APPLICABLE |  |"]
        self.assertTrue(check_triage(silent, ["skill"]))


class Lenses(unittest.TestCase):
    def test_one_replica_chart_is_a_blocking_cq_finding_for_the_implementer(
        self,
    ) -> None:
        step = _step(4)
        self.assertIn("`k8s-quality-reviewer`", step)
        self.assertIn("A chart with one replica is a blocking `CQ-n` finding", step)
        agent = (PLUGIN / "agents" / "k8s-quality-reviewer.md").read_text("utf-8")
        self.assertIn("replicas of at least 2", agent)
        self.assertIn("Each finding has an id `CQ-n`", agent)
        remediation = _step(5)
        self.assertIn("`platform-implementer` as one task", remediation)
        self.assertIn("every blocking finding", remediation)

    def test_every_lens_agent_exists_and_has_no_write_tool(self) -> None:
        lenses = {
            "k8s-quality-reviewer": "CQ-n",
            "security-reviewer": "SEC-n",
            "rollout-safety-reviewer": "RS-n",
            "fr-nfr-reviewer": "FRN-n",
        }
        step = _step(4)
        for agent, ident in lenses.items():
            body = (PLUGIN / "agents" / f"{agent}.md").read_text("utf-8")
            tools = re.search(r"^tools: (.*)$", body, flags=re.M).group(1)
            self.assertNotRegex(tools, r"Write|Edit")
            self.assertIn(f"`{agent}`", step)
            if ident:
                self.assertIn(f"`{ident}`", step)

    def test_lenses_are_independent_and_read_only(self) -> None:
        step = _step(4)
        for needle in (
            "in parallel",
            "read-only",
            "never the session of the implementer",
            "no fallback to a self-review",
        ):
            self.assertIn(needle, step)


class GateLoop(unittest.TestCase):
    def test_gate_model_is_the_profile_value_or_a_checked_model_option(self) -> None:
        step = _step(6)
        self.assertIn("the model of `models.review`", step)
        self.assertIn("the `--model ID` value of the command line", step)
        self.assertIn("`project.repo`", _section("Inputs"))

    def test_gate_runs_to_zero_new_findings_within_the_guard(self) -> None:
        step = _step(6)
        for needle in (
            'fr_nfr_gate.py" --pr N --repo OWNER/REPO',
            "--bundle specs/<N>-<slug>",
            "--iteration I --max-iterations 5",
            "`models.review`",
            "`FR_NFR_NEW_FINDINGS: 0`",
            "a non-zero exit and a refused model are a failed gate",
            "ends `ESCALATED`",
        ):
            self.assertIn(needle, step)
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))

    def test_gate_options_exist_in_the_script(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(PLUGIN / "scripts" / "fr_nfr_gate.py"), "-h"],
            capture_output=True,
            text=True,
            check=False,
        )
        for option in ("--pr", "--repo", "--bundle", "--profile", "--iteration"):
            self.assertIn(option, proc.stdout)
        self.assertIn("--max-iterations", proc.stdout)

    def test_the_loop_only_ends_on_the_last_line(self) -> None:
        def ends_clean(output: str) -> bool:
            last = output.rstrip("\n").splitlines()[-1] if output.strip() else ""
            return last == "FR_NFR_NEW_FINDINGS: 0"

        self.assertTrue(ends_clean("best-practice: 0\nFR_NFR_NEW_FINDINGS: 0\n"))
        self.assertFalse(ends_clean("FR_NFR_NEW_FINDINGS: 2\n"))
        self.assertFalse(ends_clean(""))

    def test_no_state_is_written_by_the_command(self) -> None:
        self.assertIn("never commits", _text().replace("\n", " "))
        self.assertNotRegex(
            _text(), r"gh api[^\n]*(-X|--method) *(POST|PUT|PATCH|DELETE)"
        )


if __name__ == "__main__":
    unittest.main()
