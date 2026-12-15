"""Story 5.12: the rewritten do-sdlc-implement command (FR-3, FR-6, FR-16)."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import flag_files  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

COMMAND = PLUGIN / "commands" / "do-sdlc-implement.md"
FIXTURES = PLUGIN / "tests" / "fixtures"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
EXIT = "all stories implemented and the Ralph exit signal is true"
SUBJECT = re.compile(
    r"^(feat|fix|refactor|build|chore|ci|docs|style|perf|test)\(#[0-9]+\): .*"
)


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
    def test_frontmatter_and_sections(self) -> None:
        head = _text().split("---")[1]
        self.assertIn("[--model ID]", head)
        self.assertIn("allowed-tools:", head)
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)

    def test_guard_exit_string_and_escalation(self) -> None:
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        self.assertIn(f"`{EXIT}`", _text())
        block = _section("Failure escalation")
        self.assertIn(f"exit_condition: {EXIT}", block)
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])

    def test_reader_then_validate_profile_first(self) -> None:
        step1 = _step(1)
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        found = HELPER.search(_section("Procedure"))
        self.assertEqual(found.group(1), "validate_profile")
        self.assertGreater(found.start(), step1.index("VERIFIED"))

    def test_helpers_exist_and_no_bare_python(self) -> None:
        for name in set(HELPER.findall(_text())):
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file(), name)
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_no_model_names_or_banned_words_in_prose(self) -> None:
        text = _text()
        self.assertNotRegex(
            text.replace("claude-sonnet-", ""),
            r"(?i)\b(sonnet|opus|haiku|gpt|gemini)\b",
        )
        self.assertNotRegex(text, r"(?i)subagent|sub-agent|main agent|Agent tool")


class GateOne(unittest.TestCase):
    def test_gate_conditions_and_fail_closed(self) -> None:
        step = _step(2)
        for needle in (
            "`gate-1-approved`",
            "`unlabeled`",
            "posting identity",
            "`write` permission or lower",
            "`admin` or `maintain`",
            "a GET that fails",
            "`GATE1: pending`",
            "starts nothing",
            "`ESCALATED`",
            "writes no `target/do-sdlc/pr-body.md`",
            "collaborators/ACTOR/permission",
            "the latest `labeled` event of",
            "--repo OWNER/REPO --allow-network --gate1-approved-by LOGIN",
            "Every later sync in this stage",
        ):
            self.assertIn(needle, step)

    def test_gate_runs_before_the_model_check_and_any_start(self) -> None:
        procedure = _section("Procedure")
        self.assertLess(
            procedure.index("2. Gate 1"), procedure.index("3. Check the model")
        )
        self.assertLess(
            procedure.index("3. Check the model"), procedure.index("5. Stage the plan")
        )

    def test_the_label_is_only_read_never_written(self) -> None:
        self.assertNotRegex(
            _text(), r"gh api[^\n]*(-X|--method) *(POST|PUT|PATCH|DELETE)"
        )
        self.assertIn("never a write", _step(2))


class PullRequestBody(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_command_writes_body_with_bundle_and_soak_note(self) -> None:
        step = _step(9)
        for needle in (
            "target/do-sdlc/pr-body.md",
            "Bundle: specs/<N>-<slug>",
            "Soak note:",
            "`qa-cohort`",
            "missing soak note",
            "writes no body",
            'flag_files.py" ladder',
        ):
            self.assertIn(needle, step)

    def _ladder(self, body: str | None) -> tuple[int, str]:
        ladder = FIXTURES / "flags" / "ladder"
        argv = [
            "ladder",
            "--base",
            str(ladder / "step-qa.yaml"),
            "--head",
            str(ladder / "step-1.yaml"),
            "--flag",
            "billing.new-invoice-view",
            "--rules",
            str(ladder / "rules.yml"),
        ]
        if body is not None:
            path = self.tmp / "pr-body.md"
            path.write_text(body, encoding="utf-8")
            argv += ["--pr-body", str(path)]
        proc = subprocess.run(
            [sys.executable, "-I", str(PLUGIN / "scripts" / "flag_files.py"), *argv],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, proc.stdout + proc.stderr

    def test_a_step_past_the_qa_cohort_needs_the_soak_note(self) -> None:
        code, out = self._ladder(None)
        self.assertEqual(code, 1, out)
        self.assertIn("missing soak note", out)
        code, out = self._ladder("Bundle: specs/1-x\nSoak note: 24h, no breach\n")
        self.assertEqual(code, 0, out)

    def test_the_soak_pattern_is_the_one_the_command_documents(self) -> None:
        self.assertTrue(flag_files._SOAK.search("Soak note: a day"))


FAKE_BMALPH = """#!{python}
import json, os, sys
with open(os.environ["FAKE_BMALPH_LOG"], "w", encoding="utf-8") as fh:
    json.dump(
        {{"argv": sys.argv[1:], "model": os.environ.get("ANTHROPIC_MODEL")}}, fh
    )
"""


def command_drivers() -> dict[str, str]:
    """The backend to driver mapping, read from the backticked literals of step 5."""
    pattern = r"detected `(\w+)` backend runs `bmalph run --driver ([\w-]+)`"
    found = re.findall(pattern, _step(5))
    return dict(found)


def command_model_variable() -> str:
    """The environment variable of the model, read from step 3."""
    text = _step(3).replace("\n", " ")
    match = re.search(r"is set as `([A-Z_]+)` in the environment", text)
    assert match is not None
    return match.group(1)


class FakeLauncher:
    """Starts a fake bmalph with the model of the profile or of the command line.

    The refusal is the one of the shipped profile validator, never a copy of it.
    """

    def __init__(self, directory: pathlib.Path) -> None:
        self.log = directory / "bmalph.json"
        self.binary = directory / "bmalph"
        self.binary.write_text(FAKE_BMALPH.format(python=sys.executable), "utf-8")
        self.binary.chmod(self.binary.stat().st_mode | stat.S_IXUSR)

    def run(self, profile: dict, backend: str, cli_model: str | None = None) -> dict:
        if cli_model is not None:
            models = dict(profile["models"], implement=cli_model)
            profile = dict(profile, models=models)
        findings = validate_profile.validate(profile)
        if any("models.implement" in key for key, _ in findings):
            raise ValueError("implement model refused before bmalph starts")
        driver = command_drivers()[backend]
        env = dict(
            os.environ,
            **{command_model_variable(): profile["models"]["implement"]},
            FAKE_BMALPH_LOG=str(self.log),
        )
        subprocess.run(
            [str(self.binary), "run", "--driver", driver],
            env=env,
            check=True,
        )
        return json.loads(self.log.read_text("utf-8"))


class ModelRouting(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.launcher = FakeLauncher(self.tmp)

    def _profile(self) -> dict:
        return miniyaml.loads((FIXTURES / "profiles" / "valid.yml").read_text("utf-8"))

    def test_pattern_is_the_one_of_the_profile_schema(self) -> None:
        self.assertEqual(validate_profile.MODEL_PATTERNS["implement"], "claude-sonnet-")

    def test_fake_bmalph_receives_the_profile_model_and_the_driver(self) -> None:
        profile = self._profile()
        for backend, driver in (("claude", "claude-code"), ("codex", "codex")):
            seen = self.launcher.run(profile, backend)
            self.assertEqual(seen["model"], profile["models"]["implement"])
            self.assertTrue(seen["model"].startswith("claude-sonnet-"))
            self.assertEqual(seen["argv"], ["run", "--driver", driver])

    def test_driver_mapping_and_variable_come_from_the_command_text(self) -> None:
        self.assertEqual(command_drivers(), {"claude": "claude-code", "codex": "codex"})
        self.assertEqual(command_model_variable(), "ANTHROPIC_MODEL")

    def test_valid_command_line_model_wins(self) -> None:
        seen = self.launcher.run(self._profile(), "claude", "claude-sonnet-9")
        self.assertEqual(seen["model"], "claude-sonnet-9")

    def test_an_opus_id_is_refused_before_bmalph_starts(self) -> None:
        bad = self._profile()
        bad["models"]["implement"] = "claude-opus-4"
        with self.assertRaises(ValueError):
            self.launcher.run(bad, "claude")
        with self.assertRaises(ValueError):
            self.launcher.run(self._profile(), "claude", "claude-opus-4")
        self.assertFalse(self.launcher.log.exists())

    def test_command_text_states_the_model_rule_and_the_driver_mapping(self) -> None:
        step = _step(3)
        for needle in (
            "`models.implement`",
            "`claude-sonnet-`",
            "before bmalph starts",
            "host default model is never inherited",
            "ANTHROPIC_MODEL",
        ):
            self.assertIn(needle, step)
        mapping = _step(5)
        self.assertIn("`bmalph run --driver claude-code`", mapping)
        self.assertIn("`bmalph run --driver codex`", mapping)
        self.assertIn("`bmalph implement`", mapping)
        self.assertIn("`.ralph/@fix_plan.md`", mapping)


class BreakerAndCommits(unittest.TestCase):
    def test_tripped_breaker_is_recorded_and_never_reset(self) -> None:
        step = _step(6)
        for needle in (
            "tripped Ralph circuit breaker",
            "`BLOCKED_STAGE: implement`",
            "never reset the breaker",
            "`ESCALATED`",
        ):
            self.assertIn(needle, step)
        self.assertIn(
            "Never reset a counter or a tripped Ralph circuit breaker",
            _section("Iteration guard").replace("\n", " "),
        )

    def test_quality_targets_are_make_entries(self) -> None:
        step = _step(7)
        for key in (
            "helm_lint",
            "kubeconform",
            "policy_test",
            "trivy_config",
            "pulumi_validate",
        ):
            self.assertIn(f"`make.{key}`", step)
            self.assertIn(key, validate_profile.MAKE_KEYS)
        self.assertIn("never as a raw tool", step)
        self.assertNotRegex(
            step, r"(?<![.\w])(helm|kubeconform|trivy) (lint|template|-)"
        )

    def test_commit_subjects_match_the_convention(self) -> None:
        literals = re.findall(r"`(\w+\(#\d+\): [^`]+)`", _text())
        self.assertTrue(literals)
        for subject in literals:
            self.assertRegex(subject, SUBJECT)
        self.assertRegex(_step(8), r"`type\(#N\): subject`")

    def test_hooks_are_never_bypassed_and_agents_never_commit(self) -> None:
        for line in _text().splitlines():
            if re.search(r"--no-verify|core\.hooksPath|--force", line):
                self.assertRegex(line, r"never|no ")
        self.assertIn(
            "never commits and never pushes; this command owns",
            _text().replace("\n", " "),
        )
        body = (PLUGIN / "agents" / "platform-implementer.md").read_text("utf-8")
        self.assertIn("Never commit, push, tag or open a pull request", body)


if __name__ == "__main__":
    unittest.main()
