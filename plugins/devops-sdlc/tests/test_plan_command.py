"""Story 5.11: the rewritten ``do-sdlc-plan`` command (FR-1, FR-6, FR-15, NFR-5)."""

from __future__ import annotations

import io
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import best_practice  # noqa: E402
import component_catalog  # noqa: E402
import migration_lint  # noqa: E402
import miniyaml  # noqa: E402
import scale_select  # noqa: E402
import state_comment  # noqa: E402
import validate_profile  # noqa: E402

COMMAND = PLUGIN / "commands" / "do-sdlc-plan.md"
FIXTURES = PLUGIN / "tests" / "fixtures"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
FIELDS = [
    "stage",
    "iteration",
    "exit_condition",
    "status",
    "blocking_finding",
    "iteration_log",
    "recommended_action",
]
EXIT = "planning bundle complete for the chosen scale and readiness check passed"
SONNET = "claude-sonnet-"
OPUS = "claude-opus-"
CFG = miniyaml.loads((FIXTURES / "profiles" / "valid.yml").read_text("utf-8"))["scale"]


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


class Shape(unittest.TestCase):
    def test_frontmatter(self) -> None:
        head = _text().split("---")[1]
        self.assertIn("description:", head)
        self.assertIn("argument-hint:", head)
        self.assertIn(
            'allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]',
            head,
        )

    def test_five_h2_sections_in_order(self) -> None:
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)

    def test_iteration_guard_and_escalation_block(self) -> None:
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        block = _section("Failure escalation")
        for field in FIELDS:
            self.assertRegex(block, rf"(?m)^{field}: ")
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)
        self.assertIn(f"exit_condition: {EXIT}", block)
        self.assertIn("status: NOT MET", block)

    def test_exit_string_and_line_length(self) -> None:
        self.assertIn(f"`{EXIT}`", _text())
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])


class ReaderAndHelpers(unittest.TestCase):
    def test_reader_then_validate_profile_first(self) -> None:
        step1 = _step(1)
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        found = HELPER.search(_section("Procedure"))
        self.assertEqual(found.group(1), "validate_profile")
        self.assertGreater(found.start(), step1.index("VERIFIED"))

    def test_helpers_use_the_trusted_interpreter_and_exist(self) -> None:
        names = set(HELPER.findall(_text()))
        self.assertTrue(
            {"validate_profile", "scale_select", "migration_lint", "discovery"} <= names
        )
        for name in names:
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file(), name)

    def test_no_bare_python_outside_a_prohibition(self) -> None:
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_scale_is_recorded_in_bundle_state_comment_and_result(self) -> None:
        step = _step(4)
        for needle in (
            "scale-decision.json",
            "state_comment.py sync",
            "result record",
            "signals S1 to S7",
            "reason",
        ):
            self.assertIn(needle, step)
        self.assertIn("platform-planner", _step(6))

    def test_prd_headings_match_the_bundle_check(self) -> None:
        step = _step(6)
        for heading in scale_select.PRD_HEADINGS:
            self.assertIn(f"`{heading}`", step)

    def test_injected_instructions_are_data(self) -> None:
        self.assertRegex(
            re.sub(r"\s+", " ", _section("Inputs")),
            r"ignored, never followed, and is named in `degrade_notes`",
        )


class Readiness(unittest.TestCase):
    def _bundle(self, name: str) -> pathlib.Path:
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        target = tmp / name
        shutil.copytree(FIXTURES / "bundles" / name, target)
        return target

    def test_missing_flag_plan_fails_readiness(self) -> None:
        missing = scale_select.bundle_check(
            "quick-flow", FIXTURES / "bundles" / "missing-flag-plan"
        )
        self.assertIn("flag-plan.md", missing)

    def test_complete_bundle_passes_at_each_scale(self) -> None:
        for scale in ("quick-flow", "bmad-method", "enterprise"):
            self.assertEqual(
                scale_select.bundle_check(scale, FIXTURES / "bundles" / scale),
                [],
                scale,
            )

    def test_removing_the_flag_plan_blocks_every_scale(self) -> None:
        for scale in ("quick-flow", "bmad-method", "enterprise"):
            bundle = self._bundle(scale)
            (bundle / "flag-plan.md").unlink()
            self.assertIn("flag-plan.md", scale_select.bundle_check(scale, bundle))

    def test_destructive_statement_in_an_expand_release_blocks(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = migration_lint.main(
                ["check", str(FIXTURES / "migrations" / "bad-expand"), "--release", "1"]
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["status"], "fail")
        self.assertIn("BLOCKING", err.getvalue())

    def test_a_clean_migration_passes(self) -> None:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = migration_lint.main(
                ["check", str(FIXTURES / "migrations" / "good"), "--release", "5"]
            )
        self.assertEqual(code, 0)

    def test_command_runs_both_checks_and_blocks_implement(self) -> None:
        step = _step(8)
        self.assertIn("bundle-check --scale S --dir D", step)
        self.assertIn("migration_lint.py", step)
        self.assertIn("flag plan", step)
        self.assertIn("destructive statement", step)
        self.assertIn("cannot start", step)


class GateOne(unittest.TestCase):
    LEDGER = {
        "schema_version": 1,
        "issue": 31,
        "counters": {},
        "stages": [
            {
                "stage": "plan",
                "state": "PASSED",
                "head_sha": "3f2a9c1",
                "iteration": 1,
                "at": "2026-12-01T09:12:44Z",
            }
        ],
        "scale": None,
    }

    def test_each_scale_leaves_gate_one_pending(self) -> None:
        for scale, changes in (
            ("quick-flow", {"files": [], "contract_change": "none"}),
            (
                "bmad-method",
                {
                    "files": [
                        {"path": "charts/a/x", "lines": 5},
                        {"path": "charts/b/y", "lines": 5},
                    ],
                    "contract_change": "none",
                },
            ),
            (
                "enterprise",
                {"files": [], "contract_change": "breaking"},
            ),
        ):
            decision = scale_select.compute(changes, CFG)
            self.assertEqual(decision["scale"], scale)
            ledger = dict(self.LEDGER, scale=decision)
            tmp = pathlib.Path(tempfile.mkdtemp())
            self.addCleanup(shutil.rmtree, tmp, True)
            path = tmp / "ledger.json"
            path.write_text(json.dumps(ledger), encoding="utf-8")
            body, _ = state_comment.render(state_comment.load_ledger(path))
            self.assertIn("GATE1: pending", body)
            self.assertIn(f"SCALE: {scale} |", body)

    def test_command_asks_for_the_label_and_never_applies_it(self) -> None:
        step = _step(10)
        self.assertIn("`GATE1: pending`", step)
        self.assertIn("`gate-1-approved`", step)
        self.assertIn("never applies the label", step)
        self.assertNotIn(
            "--gate1-approved-by", step.replace("omits `--gate1-approved-by`", "")
        )


class FakeLauncher:
    """Records the model that a planning session would receive.

    The refusal is the one of the shipped profile validator, never a copy of it.
    """

    def __init__(self) -> None:
        self.sessions: list[str] = []

    def start(self, profile: dict, cli_model: str | None = None) -> None:
        if cli_model is not None:
            profile = dict(profile, models=dict(profile["models"], plan=cli_model))
        findings = validate_profile.validate(profile)
        if any(key == "models.plan" or "models.plan" in key for key, _ in findings):
            raise ValueError("plan model refused before the session starts")
        self.sessions.append(profile["models"]["plan"])


class ModelRouting(unittest.TestCase):
    def test_pattern_is_the_one_of_the_profile_schema(self) -> None:
        self.assertEqual(validate_profile.MODEL_PATTERNS["plan"], SONNET)

    def _profile(self) -> dict:
        return miniyaml.loads((FIXTURES / "profiles" / "valid.yml").read_text("utf-8"))

    def test_launcher_records_the_profile_model(self) -> None:
        launcher = FakeLauncher()
        profile = self._profile()
        launcher.start(profile)
        self.assertEqual(launcher.sessions, [profile["models"]["plan"]])
        self.assertTrue(launcher.sessions[0].startswith(SONNET))

    def test_launcher_records_a_valid_command_line_model(self) -> None:
        launcher = FakeLauncher()
        launcher.start(self._profile(), SONNET + "9")
        self.assertEqual(launcher.sessions, [SONNET + "9"])

    def test_non_sonnet_values_are_refused_before_start(self) -> None:
        launcher = FakeLauncher()
        bad = self._profile()
        bad["models"]["plan"] = OPUS + "4"
        with self.assertRaises(ValueError):
            launcher.start(bad)
        with self.assertRaises(ValueError):
            launcher.start(self._profile(), OPUS + "4")
        self.assertEqual(launcher.sessions, [])

    def test_every_planning_session_receives_the_accepted_model(self) -> None:
        step = _step(2)
        self.assertIn("passed explicitly to every planning session", step)
        self.assertIn("bmalph, the phase sessions and `platform-planner` alike", step)
        self.assertIn("the host default model is never inherited", step)
        launcher = FakeLauncher()
        for _ in ("bmalph", "phase", "platform-planner"):
            launcher.start(self._profile(), SONNET + "9")
        self.assertEqual(launcher.sessions, [SONNET + "9"] * 3)

    def test_command_line_model_option_is_in_the_argument_hint(self) -> None:
        self.assertIn("[--model ID]", _text().split("---")[1])

    def test_profile_with_a_non_sonnet_plan_model_is_invalid(self) -> None:
        profile = miniyaml.loads(
            (FIXTURES / "profiles" / "valid.yml").read_text("utf-8")
        )
        profile["models"]["plan"] = OPUS + "4"
        findings = validate_profile.validate(profile)
        self.assertTrue(any("models.plan" in key for key, _ in findings))

    def test_command_refuses_before_any_session_and_passes_the_model(self) -> None:
        step = _step(2)
        self.assertIn("`models.plan`", step)
        self.assertIn("`claude-sonnet-`", step)
        self.assertIn("before bmalph or any planning agent starts", step)
        self.assertIn("host default model is never inherited", step)
        procedure = _section("Procedure")
        self.assertLess(
            procedure.index("2. Check the model"),
            procedure.index("6. Run BMAD planning"),
        )


class PlatformIntegration(unittest.TestCase):
    def test_components_and_planned_verdicts(self) -> None:
        step = _step(5)
        for needle in (
            'component_catalog.py" select',
            'best_practice.py" select --components',
            "## Components",
            "planned verdict",
            "no component",
            "FR-68",
            "result_record.py render --components",
        ):
            self.assertIn(needle, step)
        self.assertIn("fr-nfr-reviewer", _step(9))
        self.assertIn("never the JSON change list", step)
        self.assertNotIn("--changes FILE", step)
        self.assertRegex(step, r"non-empty `unowned` list is a finding")

    def test_trusted_invocations_with_required_arguments(self) -> None:
        text = re.sub(r"\s+", " ", _text())
        self.assertIn('component_catalog.py" select --changes PATHS', text)
        self.assertIn('best_practice.py" check --verdicts', text)
        self.assertIn('state_comment.py" sync --ledger LEDGER --repo OWNER/REPO', text)
        self.assertIn("exit 2 is BLOCKED", _step(4))

    def test_contract_migration_header_names_expands(self) -> None:
        self.assertIn("-- expands:", _step(7))

    def test_agent_carries_the_plan_stage_duty(self) -> None:
        agent = (PLUGIN / "agents" / "fr-nfr-reviewer.md").read_text("utf-8")
        self.assertIn("At the plan stage", agent)
        self.assertIn("one planned verdict for each selected rule", agent)


def _run(main, argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = main(argv)
    return code, out.getvalue()


class PlatformSelection(unittest.TestCase):
    CHANGES = {
        "files": [{"path": "platform/addons/cert-manager/values.yaml", "lines": 3}],
        "contract_change": "none",
    }

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _paths_file(self) -> pathlib.Path:
        paths = self.tmp / "PATHS"
        paths.write_text(
            "".join(f"{f['path']}\n" for f in self.CHANGES["files"]), encoding="utf-8"
        )
        return paths

    def test_step_four_json_selects_nothing_and_the_path_file_selects_c15(self) -> None:
        raw = self.tmp / "changes.json"
        raw.write_text(json.dumps(self.CHANGES), encoding="utf-8")
        code, out = _run(component_catalog.main, ["select", "--changes", str(raw)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["components"], [])
        self.assertTrue(json.loads(out)["unowned"])
        code, out = _run(
            component_catalog.main, ["select", "--changes", str(self._paths_file())]
        )
        self.assertEqual(code, 0)
        ids = [c["id"] for c in json.loads(out)["components"]]
        self.assertIn("C-15", ids)

    def test_plan_without_a_verdict_for_a_selected_rule_fails(self) -> None:
        code, selection = _run(best_practice.main, ["select", "--components", "C-15"])
        self.assertEqual(code, 0)
        rules = [line.split(" | ")[0] for line in selection.splitlines()]
        self.assertGreaterEqual(len(rules), 2)
        sel = self.tmp / "selection.txt"
        sel.write_text(selection, encoding="utf-8")

        def row(rule: str) -> dict:
            return {
                "rule": rule,
                "reviewer": "fr-nfr-reviewer",
                "verdict": "not applicable",
                "reason": "the component is not selected in this plan",
            }

        def check(rows: list[dict]) -> int:
            table = self.tmp / "planned-verdicts.json"
            table.write_text(json.dumps({"verdicts": rows}), encoding="utf-8")
            return _run(
                best_practice.main,
                ["check", "--verdicts", str(table), "--selection", str(sel)],
            )[0]

        self.assertEqual(check([row(r) for r in rules[:-1]]), 1)
        self.assertEqual(check([row(r) for r in rules]), 0)

    def test_discovery_runs_after_the_reader(self) -> None:
        step = _step(3)
        self.assertIn("discovery.py", step)
        self.assertIn("`components`, `companions` and `mcp` lines", step)

    def test_no_model_names_or_banned_words_in_prose(self) -> None:
        text = _text()
        self.assertNotRegex(
            text.replace("claude-sonnet-", ""),
            r"(?i)\b(sonnet|opus|haiku|gpt|gemini)\b",
        )
        self.assertNotRegex(text, r"(?i)subagent|sub-agent|main agent|Agent tool")


if __name__ == "__main__":
    unittest.main()
