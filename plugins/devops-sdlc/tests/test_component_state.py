"""Exercise the component state against fixture repositories built at test time."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
import component_state as subject  # noqa: E402
import test_prompt_contracts as contracts  # noqa: E402

PLUGIN = TESTS.parent
REPOSITORY = PLUGIN.parents[1]
SCRIPT = TESTS / "component_state.py"
WORKFLOW = REPOSITORY / ".github/workflows/devops-quality.yml"
PREFIX = "plugins/devops-sdlc"
GIT_ENV = {
    **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def run_git(cwd, *args):
    command = [
        "git",
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "-c",
        "tag.gpgsign=false",
        "-c",
        "core.hooksPath=" + os.devnull,
        *args,
    ]
    result = subprocess.run(
        command, cwd=cwd, env=GIT_ENV, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def skill_text(name, description, kind="skill"):
    needles = "\n".join(contracts.CONTRACTS[kind].values())
    return f'---\ndescription: "{description}"\n---\n# {name}\n{needles}\n'


def guide_text(entries):
    return "\n".join(
        f"- [{name}](skills/{name}/SKILL.md) — {text}" for name, text in entries.items()
    )


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_base(plugin):
    needles = {k: "\n".join(v.values()) for k, v in contracts.CONTRACTS.items()}
    write(plugin, "commands/do.md", needles["command"])
    write(plugin, "commands/other.md", needles["command"])
    write(plugin, "agents/gone.md", needles["agent"])
    write(plugin, "agents/stay.md", needles["agent"])
    write(plugin, "skills/old/SKILL.md", skill_text("old", "Old skill."))
    for guide in ("AI-AGENT-GUIDE.md", "SKILL-DECISION-GUIDE.md"):
        write(plugin, f"skills/{guide}", guide_text({"old": "Old skill."}))


MANIFEST = {
    "additions": [
        {"path": "skills/new/SKILL.md", "kind": "skill", "story": "4.1", "epic": 4},
        {"path": "agents/later.md", "kind": "agent", "story": "5.8", "epic": 5},
        {"path": "agents/last.md", "kind": "agent", "story": "6.1", "epic": 6},
        {"path": "skills/wide/SKILL.md", "kind": "skill", "story": "8.2", "epic": 8},
    ],
    "retiring": [
        {"path": "agents/gone.md", "kind": "agent", "story": "7.1", "epic": 7},
    ],
}


class Fixture:
    """A temporary git repository whose plugin sits below plugins/devops-sdlc."""

    def __init__(self, test, base_files=None):
        directory = tempfile.TemporaryDirectory()
        test.addCleanup(directory.cleanup)
        self.repo = Path(directory.name) / "repo"
        self.plugin = self.repo / PREFIX
        self.plugin.mkdir(parents=True)
        run_git(self.repo, "init", "-q")
        build_base(self.plugin)
        for relative, text in (base_files or {}).items():
            write(self.plugin, relative, text)
        run_git(self.repo, "add", "-A")
        run_git(self.repo, "commit", "-q", "-m", "base")
        run_git(self.repo, "tag", subject.BASE_TAG)
        self.manifest = copy.deepcopy(MANIFEST)

    def add_new_skill(self):
        write(self.plugin, "skills/new/SKILL.md", "# new\nno contract needles\n")

    def rewrite_command(self):
        write(self.plugin, "commands/other.md", "# rewritten\nno needles\n")

    def retire(self):
        (self.plugin / "agents/gone.md").unlink()

    def add_undeclared(self):
        write(self.plugin, "skills/rogue/SKILL.md", "# rogue\n")

    def problems(self, epic):
        return subject.problems(epic, self.plugin, manifest=self.manifest)


class ClassificationTests(unittest.TestCase):
    def test_every_file_is_classified_by_blob_comparison(self):
        fixture = Fixture(self)
        fixture.add_new_skill()
        fixture.rewrite_command()
        fixture.retire()
        (fixture.plugin / "skills/old/__pycache__").mkdir()
        write(fixture.plugin, "skills/old/__pycache__/x.pyc", "cache")
        states = subject.classify(fixture.plugin)
        self.assertEqual(states["commands/do.md"], subject.UNCHANGED)
        self.assertEqual(states["commands/other.md"], subject.REWRITTEN)
        self.assertEqual(states["agents/gone.md"], subject.RETIRED)
        self.assertEqual(states["skills/new/SKILL.md"], subject.ADDED)
        self.assertNotIn("skills/old/__pycache__/x.pyc", states)

    def test_component_and_kind_mapping(self):
        self.assertEqual(
            subject.component_of("skills/a/references/x.md"), "skills/a/SKILL.md"
        )
        self.assertEqual(subject.component_of("skills/GUIDE.md"), "skills/GUIDE.md")
        self.assertEqual(subject.component_of("agents/a.md"), "agents/a.md")
        self.assertEqual(subject.kind_of("commands/a.md"), "command")
        self.assertEqual(subject.kind_of("agents/a.md"), "agent")
        self.assertEqual(subject.kind_of("skills/a/SKILL.md"), "skill")
        self.assertEqual(subject.kind_of("skills/GUIDE.md"), "guide")

    def test_base_set_counts_the_fixture_components(self):
        base = subject.base_set(Fixture(self).plugin)
        self.assertEqual(
            {k: len(v) for k, v in base.items()},
            {"command": 2, "agent": 2, "skill": 1, "guide": 2},
        )

    def test_plugin_without_component_directories_has_an_empty_tree(self):
        fixture = Fixture(self)
        empty = fixture.repo / "elsewhere"
        empty.mkdir()
        self.assertEqual(subject.tree_files(empty), {})
        self.assertEqual(subject.base_files(empty), {})

    def test_real_base_set_has_the_0_1_0_counts(self):
        base = subject.base_set(PLUGIN)
        self.assertEqual(
            {k: len(v) for k, v in base.items()},
            {"command": 8, "agent": 7, "skill": 14, "guide": 2},
        )


class BaseRefTests(unittest.TestCase):
    def test_tag_resolves_first_then_the_commit_then_fails_closed(self):
        fixture = Fixture(self)
        self.assertEqual(subject.resolve_base(fixture.plugin), subject.BASE_TAG)
        with mock.patch.dict(os.environ, {subject.BASE_ENV: "HEAD"}):
            self.assertEqual(subject.resolve_base(fixture.plugin), "HEAD")
        with mock.patch.dict(os.environ, {subject.BASE_ENV: "no-such-ref"}):
            with self.assertRaises(subject.ComponentStateError) as raised:
                subject.resolve_base(fixture.plugin)
        self.assertIn("no-such-ref", str(raised.exception))
        self.assertIn(subject.BASE_COMMIT, str(raised.exception))
        run_git(fixture.repo, "tag", "-d", subject.BASE_TAG)
        head = run_git(fixture.repo, "rev-parse", "HEAD")
        with mock.patch.object(subject, "BASE_COMMIT", head[:7]):
            self.assertEqual(subject.resolve_base(fixture.plugin), head[:7])

    def test_unrunnable_git_and_missing_repository_fail_closed(self):
        with mock.patch.object(subject.subprocess, "run", side_effect=OSError("gone")):
            with self.assertRaises(subject.ComponentStateError):
                subject.git(PLUGIN, "status")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(subject.ComponentStateError):
                subject.resolve_base(Path(directory))

    def test_shallow_clone_exits_one_naming_the_missing_ref_and_never_skips(self):
        fixture = Fixture(self)
        write(fixture.plugin, "commands/extra.md", "# extra\n")
        run_git(fixture.repo, "add", "-A")
        run_git(fixture.repo, "commit", "-q", "-m", "second")
        clone = fixture.repo.parent / "clone"
        run_git(
            fixture.repo.parent,
            "clone",
            "-q",
            "--depth",
            "1",
            f"file://{fixture.repo}",
            str(clone),
        )
        self.assertEqual(run_git(clone, "rev-parse", "--is-shallow-repository"), "true")
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                str(SCRIPT),
                "check",
                "--epic",
                "1",
                "--root",
                str(clone / PREFIX),
            ],
            capture_output=True,
            text=True,
            check=False,
            env=GIT_ENV,
        )
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(subject.BASE_TAG, result.stderr)
        self.assertIn(subject.BASE_COMMIT, result.stderr)
        self.assertNotIn("skip", (result.stdout + result.stderr).lower())

    def test_runtime_job_checks_out_the_full_history(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        job = text.split("  runtime:", 1)[1]
        step = re.search(
            r"uses: actions/checkout@\S+[^\n]*\n\s+with:\n((?:\s{10}\S[^\n]*\n)+)", job
        )
        self.assertIsNotNone(step)
        self.assertRegex(step.group(1), r"(?m)^\s+fetch-depth: 0$")


class ManifestTests(unittest.TestCase):
    def test_real_manifest_declares_the_planned_components(self):
        manifest = subject.load_manifest()
        by_epic = {}
        for entry in manifest["additions"]:
            by_epic.setdefault(entry["epic"], []).append(entry["kind"])
        self.assertEqual(by_epic[4], ["skill"] * 10)
        self.assertEqual(by_epic[5], ["agent"] * 6)
        self.assertEqual(len(manifest["retiring"]), 7)
        self.assertEqual({e["epic"] for e in manifest["retiring"]}, {7})
        self.assertIn(
            "agents/sdlc-orchestrator.md", {e["path"] for e in manifest["additions"]}
        )

    def test_unknown_epic_and_duplicate_entries_are_rejected(self):
        for data in (
            {"additions": [{"path": "a", "epic": 9}], "retiring": []},
            {
                "additions": [{"path": "a", "epic": 4}],
                "retiring": [{"path": "a", "epic": 7}],
            },
        ):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "manifest.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(subject.ComponentStateError):
                    subject.load_manifest(path)


class RequiredTests(unittest.TestCase):
    def test_required_sets_follow_the_epic_rank_on_the_real_base(self):
        sizes = {epic: len(subject.required(epic)) for epic in range(1, 8)}
        self.assertEqual(sizes, {1: 31, 2: 31, 3: 31, 4: 41, 5: 47, 6: 47, 7: 40})
        self.assertEqual(subject.required(5), subject.required(6))
        seven = subject.required(7)
        self.assertEqual(
            (
                sum(p.startswith("commands/") for p in seven),
                sum(p.startswith("agents/") for p in seven),
                sum(p.count("/") == 2 for p in seven if p.startswith("skills/")),
                sum(p.count("/") == 1 for p in seven if p.startswith("skills/")),
            ),
            (8, 10, 20, 2),
        )

    def test_epic_outside_one_to_seven_is_rejected(self):
        for epic in (0, 8):
            with self.subTest(epic=epic), self.assertRaises(ValueError):
                subject.required(epic)

    def test_epic_eight_additions_sit_between_epics_four_and_five(self):
        fixture = Fixture(self)
        manifest = fixture.manifest
        self.assertNotIn(
            "skills/wide/SKILL.md",
            subject.required(4, fixture.plugin, manifest=manifest),
        )
        self.assertIn(
            "skills/wide/SKILL.md",
            subject.required(5, fixture.plugin, manifest=manifest),
        )
        self.assertNotIn(
            "agents/gone.md", subject.required(7, fixture.plugin, manifest=manifest)
        )
        self.assertIn(
            "agents/gone.md", subject.required(6, fixture.plugin, manifest=manifest)
        )


class ProblemTests(unittest.TestCase):
    def test_added_rewritten_and_retired_components_pass_and_undeclared_fails(self):
        fixture = Fixture(self)
        fixture.add_new_skill()
        fixture.rewrite_command()
        fixture.retire()
        self.assertEqual(
            subject.undeclared(fixture.plugin, manifest=fixture.manifest), []
        )
        self.assertCountEqual(
            fixture.problems(7),
            [
                "missing required component: agents/later.md",
                "missing required component: agents/last.md",
                "missing required component: skills/wide/SKILL.md",
            ],
        )
        fixture.add_undeclared()
        self.assertEqual(
            subject.undeclared(fixture.plugin, manifest=fixture.manifest),
            ["skills/rogue/SKILL.md"],
        )
        self.assertIn(
            "undeclared component: skills/rogue/SKILL.md", fixture.problems(7)
        )

    def test_the_retained_suites_pass_on_the_fixture_except_the_undeclared_component(
        self,
    ):
        fixture = Fixture(self)
        fixture.add_new_skill()
        fixture.rewrite_command()
        fixture.retire()
        write(
            fixture.plugin,
            "skills/AI-AGENT-GUIDE.md",
            guide_text({"old": "Old skill.", "new": "New."}),
        )
        write(
            fixture.plugin,
            "skills/SKILL-DECISION-GUIDE.md",
            guide_text({"old": "Old skill.", "new": "New."}),
        )
        write(fixture.plugin, "skills/new/SKILL.md", skill_text("new", "New.", "skill"))
        self.assertEqual(contracts.unchanged_violations(fixture.plugin), {})
        self.assertEqual(contracts.guide_mismatches(fixture.plugin), [])
        fixture.add_undeclared()
        self.assertEqual(
            subject.undeclared(fixture.plugin, manifest=fixture.manifest),
            ["skills/rogue/SKILL.md"],
        )

    def test_unchanged_component_without_a_needle_fails_naming_its_path(self):
        fixture = Fixture(self, {"commands/do.md": "# no needles\n"})
        self.assertEqual(
            sorted(contracts.unchanged_violations(fixture.plugin)),
            ["commands/do.md"],
        )
        write(fixture.plugin, "commands/do.md", "# rewritten\n")
        self.assertEqual(contracts.unchanged_violations(fixture.plugin), {})

    def test_unchanged_guides_compare_only_unchanged_skills_until_a_guide_differs(self):
        fixture = Fixture(self)
        write(fixture.plugin, "skills/old/SKILL.md", skill_text("old", "Changed."))
        self.assertEqual(contracts.guide_mismatches(fixture.plugin), [])
        write(
            fixture.plugin,
            "skills/AI-AGENT-GUIDE.md",
            guide_text({"old": "Old skill."}) + "\n",
        )
        write(
            fixture.plugin,
            "skills/SKILL-DECISION-GUIDE.md",
            guide_text({"old": "Old skill.", "x": "y"}),
        )
        self.assertEqual(
            contracts.guide_mismatches(fixture.plugin),
            ["AI-AGENT-GUIDE.md", "SKILL-DECISION-GUIDE.md"],
        )
        write(
            fixture.plugin, "skills/AI-AGENT-GUIDE.md", guide_text({"old": "Changed."})
        )
        self.assertEqual(
            contracts.guide_mismatches(fixture.plugin), ["SKILL-DECISION-GUIDE.md"]
        )

    def test_a_skill_listed_twice_in_a_guide_is_a_mismatch(self):
        fixture = Fixture(self)
        write(
            fixture.plugin,
            "skills/AI-AGENT-GUIDE.md",
            guide_text({"old": "Old skill."}) + guide_text({"old": "Old skill."}),
        )
        self.assertEqual(
            contracts.guide_mismatches(fixture.plugin), ["AI-AGENT-GUIDE.md"]
        )

    def test_epic_four_skill_on_disk_passes_epics_one_to_three(self):
        fixture = Fixture(self)
        fixture.add_new_skill()
        for epic in (1, 2, 3, 4):
            with self.subTest(epic=epic):
                found = fixture.problems(epic)
                self.assertNotIn("undeclared", " ".join(found))
                self.assertNotIn("on disk", " ".join(found))

    def test_epic_eight_component_is_tolerated_below_epic_five(self):
        fixture = Fixture(self)
        write(fixture.plugin, "skills/wide/SKILL.md", "# wide\n")
        for epic in (1, 4, 5):
            with self.subTest(epic=epic):
                self.assertNotIn("on disk", " ".join(fixture.problems(epic)))

    def test_higher_rank_component_fails_the_lower_release_points(self):
        fixture = Fixture(self)
        write(fixture.plugin, "agents/later.md", "# later\n")
        write(fixture.plugin, "agents/last.md", "# last\n")
        for epic in (1, 2, 3, 4):
            with self.subTest(epic=epic):
                self.assertIn(
                    "component of epic 5 on disk at epic "
                    + str(epic)
                    + ": agents/later.md",
                    fixture.problems(epic),
                )
        self.assertNotIn(
            "on disk", " ".join(p for p in fixture.problems(6) if "later" in p)
        )
        found = fixture.problems(5)
        self.assertIn("component of epic 6 on disk at epic 5: agents/last.md", found)
        self.assertNotIn(
            "agents/later.md", " ".join(p for p in found if "on disk" in p)
        )

    def test_rewritten_base_component_fails_only_epics_one_to_four(self):
        fixture = Fixture(self)
        fixture.rewrite_command()
        self.assertIn(
            "rewritten base component: commands/other.md", fixture.problems(4)
        )
        self.assertNotIn(
            "rewritten base component: commands/other.md", fixture.problems(5)
        )

    def test_missing_base_component_and_unretired_component_are_named(self):
        fixture = Fixture(self)
        fixture.retire()
        self.assertIn("missing required component: agents/gone.md", fixture.problems(6))
        write(fixture.plugin, "agents/gone.md", "# back\n")
        self.assertIn(
            "retired component still present: agents/gone.md", fixture.problems(7)
        )


PINNED_BASE = {
    "commands/do-sdlc.md": "command",
    "commands/do-sdlc-qa.md": "command",
    "agents/qa-infrastructure-tester.md": "agent",
    "agents/plain.md": "agent",
    "skills/terraform-terraspace/SKILL.md": "skill",
    "skills/python-pulumi/SKILL.md": "skill",
}


def pinned_fixture(test, lost=()):
    """A base tree with the pinned components; `lost` names those without needles."""
    files = {}
    for path, kind in PINNED_BASE.items():
        needles = "\n".join(contracts.CONTRACTS[kind].values())
        files[path] = "# lost\n" if path in lost else needles + "\n"
    fixture = Fixture(test, files)
    fixture.manifest = {
        "additions": [
            {"path": "agents/fresh.md", "kind": "agent", "story": "5.8", "epic": 5},
        ],
        "retiring": [],
    }
    return fixture


class BaseOrCurrentTests(unittest.TestCase):
    def read(self, fixture, path):
        return subject.base_or_current(path, fixture.plugin, manifest=fixture.manifest)

    def test_unchanged_reads_the_tree_and_rewritten_or_retired_read_the_base(self):
        fixture = pinned_fixture(self)
        base_text = (fixture.plugin / "commands/do-sdlc.md").read_text()
        self.assertEqual(self.read(fixture, "commands/do-sdlc.md"), base_text)
        write(fixture.plugin, "commands/do-sdlc.md", "# rewritten\n")
        write(fixture.plugin, "skills/python-pulumi/SKILL.md", "# rewritten\n")
        (fixture.plugin / "agents/qa-infrastructure-tester.md").unlink()
        for path in (
            "commands/do-sdlc.md",
            "skills/python-pulumi/SKILL.md",
            "agents/qa-infrastructure-tester.md",
        ):
            self.assertNotIn("rewritten", self.read(fixture, path))
        self.assertEqual(self.read(fixture, "commands/do-sdlc.md"), base_text)

    def test_a_declared_addition_reads_the_tree_and_fails_when_missing(self):
        fixture = pinned_fixture(self)
        with self.assertRaises(subject.ComponentStateError) as raised:
            self.read(fixture, "agents/fresh.md")
        self.assertIn("agents/fresh.md", str(raised.exception))
        write(fixture.plugin, "agents/fresh.md", "# fresh\n")
        self.assertEqual(self.read(fixture, "agents/fresh.md"), "# fresh\n")

    def test_a_path_in_neither_the_base_nor_the_manifest_fails_naming_it(self):
        fixture = pinned_fixture(self)
        write(fixture.plugin, "agents/rogue.md", "# rogue\n")
        with self.assertRaises(subject.ComponentStateError) as raised:
            self.read(fixture, "agents/rogue.md")
        self.assertIn("agents/rogue.md", str(raised.exception))

    def test_the_real_tree_reads_each_pinned_component(self):
        for path in contracts.PINNED:
            self.assertTrue(subject.base_or_current(path, PLUGIN))


class PathSpecificFixtureTests(unittest.TestCase):
    """Fixture trees built at test time; none is committed (ADR-37)."""

    def problems(self, fixture):
        return contracts.suite_problems(fixture.plugin)

    def test_a_rewritten_skill_without_the_old_needle_passes(self):
        fixture = pinned_fixture(self)
        write(fixture.plugin, "skills/python-pulumi/SKILL.md", "# new text\n")
        self.assertEqual(
            self.problems(fixture),
            {"unchanged": {}, "pinned": {}, "escalated": []},
        )

    def test_a_new_agent_containing_the_old_vocabulary_passes(self):
        fixture = pinned_fixture(self)
        write(fixture.plugin, "agents/fresh.md", "# fresh\nSUCCESS ESCALATED\n")
        self.assertEqual(
            self.problems(fixture),
            {"unchanged": {}, "pinned": {}, "escalated": []},
        )

    def test_a_rewritten_command_passes(self):
        fixture = pinned_fixture(self)
        write(fixture.plugin, "commands/do-sdlc.md", "# rewritten\n")
        write(fixture.plugin, "commands/do-sdlc-qa.md", "# rewritten\n")
        self.assertEqual(
            self.problems(fixture),
            {"unchanged": {}, "pinned": {}, "escalated": []},
        )

    def test_a_retired_agent_passes(self):
        fixture = pinned_fixture(self)
        (fixture.plugin / "agents/qa-infrastructure-tester.md").unlink()
        self.assertEqual(
            self.problems(fixture),
            {"unchanged": {}, "pinned": {}, "escalated": []},
        )

    def test_an_unchanged_skill_that_lost_its_needle_fails_with_atomic_reservation(
        self,
    ):
        path = "skills/terraform-terraspace/SKILL.md"
        fixture = pinned_fixture(self, lost=(path,))
        found = self.problems(fixture)
        self.assertIn("atomic reservation", found["pinned"][path])
        self.assertIn("atomic reservation", found["unchanged"][path])

    def test_an_unchanged_agent_with_the_old_vocabulary_is_listed(self):
        fixture = pinned_fixture(self)
        write(
            fixture.plugin,
            "agents/plain.md",
            (fixture.plugin / "agents/plain.md").read_text() + "ESCALATED\n",
        )
        run_git(fixture.repo, "add", "-A")
        run_git(fixture.repo, "commit", "-q", "-m", "second")
        run_git(fixture.repo, "tag", "-f", subject.BASE_TAG)
        self.assertEqual(
            contracts.escalated_agents(fixture.plugin), ["agents/plain.md"]
        )


class CommandLineTests(unittest.TestCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = subject.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_check_prints_ok_and_exits_zero_on_the_real_tree(self):
        code, out, _ = self.run_main("check", "--epic", "1")
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], "OK epic 1: 31 required components present")
        # Correction of Story 1.14 (AC4, AC5, transition tolerance): the count and the
        # ceiling follow the additions on disk. 460000 is the additive ceiling (ADR-42)
        # once an Epic 4 skill exists; 326104 is the base ceiling.
        additions = subject.load_manifest()["additions"]
        present = sum((subject.PLUGIN / e["path"]).is_file() for e in additions)
        lifted = any(
            e["epic"] == 4 and (subject.PLUGIN / e["path"]).is_file() for e in additions
        )
        ceiling = 460000 if lifted else 326104
        self.assertRegex(
            lines[1],
            rf"^CORPUS: \d+ bytes over {31 + present} components, "
            rf"ceiling {ceiling}, headroom \d+$",
        )
        self.assertRegex(
            lines[2],
            r"^SNAPSHOT: \d+ bytes in \d+ files, limits \d+ and \d+, headroom \d+$",
        )
        self.assertEqual(len(lines), 3)

    def test_check_exits_one_naming_every_problem(self):
        fixture = Fixture(self)
        fixture.add_undeclared()
        with mock.patch.object(subject, "MANIFEST", fixture_manifest(self, fixture)):
            code, out, err = self.run_main(
                "check", "--epic", "1", "--root", str(fixture.plugin)
            )
        self.assertEqual((code, out), (1, ""))
        self.assertIn("undeclared component: skills/rogue/SKILL.md", err)

    def test_script_runs_isolated_on_the_real_tree(self):
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "check", "--epic", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("OK epic 1"))

    def test_unmeasurable_state_exits_one_with_the_message(self):
        error = subject.ComponentStateError("Release base ref not found")
        with mock.patch.object(subject, "problems", side_effect=error):
            code, out, err = self.run_main("check", "--epic", "1")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Release base ref not found", err)

    def test_module_entry_point_exits_with_the_status(self):
        with (
            mock.patch.object(sys, "argv", [str(SCRIPT), "check", "--epic", "1"]),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)

    def test_epic_outside_the_range_is_rejected_by_the_parser(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            subject.main(["check", "--epic", "8"])


def pad_body(total, header):
    """A body that makes one component weigh total bytes as the loader counts."""
    return "x" * (total - len(header.encode("utf-8")))


def corpus_tree(test, size, skill=False):
    """A temporary plugin tree whose loaded corpus is exactly size bytes."""
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    root = Path(directory.name)
    header = "\n--- commands/pad.md ---\n"
    write(root, "commands/pad.md", pad_body(size, header))
    if skill:
        # A tiny Epic 4 skill sits beside the padding; the padding shrinks to fit.
        skill_header = "\n--- skills/new/SKILL.md ---\n"
        write(root, "skills/new/SKILL.md", "s")
        write(root, "commands/pad.md", pad_body(size - len(skill_header) - 1, header))
    return root


class CorpusCeilingTests(unittest.TestCase):
    def setUp(self):
        self.adapter = subject.load_module("agent_cli", subject.SCRIPTS)

    def test_ceilings_follow_the_release_points(self):
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(empty.rmdir)
        for epic in (1, 2, 3, 4):
            self.assertEqual(subject.corpus_ceiling(epic, empty, MANIFEST), 326_104)
        self.assertEqual(subject.corpus_ceiling(5, empty, MANIFEST), 592_000)
        self.assertEqual(subject.corpus_ceiling(6, empty, MANIFEST), 592_000)
        self.assertEqual(subject.corpus_ceiling(7, empty, MANIFEST), 530_000)
        with self.assertRaises(ValueError):
            subject.corpus_ceiling(9, empty, MANIFEST)

    def test_an_epic_four_skill_on_disk_lifts_epics_one_to_four(self):
        root = corpus_tree(self, 400_000, skill=True)
        for epic in (1, 2, 3, 4):
            self.assertEqual(subject.corpus_ceiling(epic, root, MANIFEST), 460_000)
            line, found = subject.corpus_check(epic, root, MANIFEST)
            self.assertEqual(found, [])
            self.assertIn("ceiling 460000", line)

    def test_the_same_corpus_without_the_skill_exits_over_the_base_ceiling(self):
        root = corpus_tree(self, 400_000)
        line, found = subject.corpus_check(1, root, MANIFEST)
        self.assertEqual(line, "")
        self.assertIn(
            "CORPUS: 400000 bytes over 1 components, ceiling 326104", found[0]
        )
        self.assertIn("headroom -73896", found[0])

    def test_corpus_equal_to_the_ceiling_passes_and_one_byte_over_fails(self):
        exact = corpus_tree(self, 326_104)
        line, found = subject.corpus_check(1, exact, MANIFEST)
        self.assertEqual(
            (line, found),
            ("CORPUS: 326104 bytes over 1 components, ceiling 326104, headroom 0", []),
        )
        over = corpus_tree(self, 326_105)
        line, found = subject.corpus_check(1, over, MANIFEST)
        self.assertEqual(line, "")
        self.assertIn("headroom -1", found[0])
        self.assertIn("ADR-38", found[0])
        self.assertIn("new ADR and story", found[0])

    def test_a_corpus_over_the_cap_fails_through_the_loader(self):
        root = corpus_tree(self, 250_000)
        write(root, "commands/second.md", "y" * 250_000)
        self.assertEqual(subject.corpus_check(5, root, MANIFEST)[1], [])
        with mock.patch.object(self.adapter, "MAX_CONTEXT", 400_000):
            line, found = subject.corpus_check(5, root, MANIFEST)
        self.assertEqual(line, "")
        self.assertIn("ceiling 592000", found[0])
        self.assertIn("Plugin context exceeds the evaluation limit", found[0])
        self.assertIn("ADR-38", found[0])

    def test_the_loader_cap_is_the_adr_46_constant(self):
        self.assertEqual(self.adapter.MAX_CONTEXT, 890_000)

    def test_the_real_corpus_loads_through_the_plugin_context_within_the_cap(self):
        _, context, components = self.adapter.plugin_context(
            PLUGIN, judge_snapshot=True
        )
        self.assertLessEqual(len(context.encode("utf-8")), self.adapter.MAX_CONTEXT)
        self.assertGreaterEqual(len(components), 31)


class SnapshotBoundTests(unittest.TestCase):
    def setUp(self):
        self.judge = subject.load_module("prompt_judge", subject.TESTS)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_files_exactly_at_the_limit_pass_and_one_more_fails(self):
        for index in range(self.judge.MAX_FILES):
            write(self.root, f"docs/{index}.md", "a")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertEqual(
            line,
            f"SNAPSHOT: {self.judge.MAX_FILES} bytes in {self.judge.MAX_FILES} files, "
            f"limits {self.judge.MAX_SNAPSHOT_BYTES} and {self.judge.MAX_FILES}, "
            f"headroom {self.judge.MAX_SNAPSHOT_BYTES - self.judge.MAX_FILES}",
        )
        write(self.root, "docs/extra.md", "a")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(line, "")
        self.assertIn(f"in {self.judge.MAX_FILES + 1} files", found[0])
        self.assertIn("Plugin inputs exceed assessment bounds.", found[0])

    def test_bytes_exactly_at_the_limit_pass_and_one_byte_more_fails(self):
        limit = self.judge.MAX_SNAPSHOT_BYTES
        each = self.judge.MAX_FILE_BYTES
        (self.root / "a.bin").write_bytes(b"a" * each)
        (self.root / "b.bin").write_bytes(b"a" * each)
        (self.root / "c.bin").write_bytes(b"a" * (limit - 2 * each))
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertIn(f"{limit} bytes in 3 files", line)
        self.assertTrue(line.endswith("headroom 0"))
        (self.root / "c.bin").write_bytes(b"a" * (limit - 2 * each + 1))
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(line, "")
        self.assertIn(f"{limit + 1} bytes in 3 files", found[0])
        self.assertIn(f"limits {limit} and {self.judge.MAX_FILES}", found[0])

    def test_a_symlink_fails_and_caches_are_not_counted(self):
        write(self.root, "docs/a.md", "a")
        write(self.root, "__pycache__/skipped.pyc", "zzzz")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertIn("1 bytes in 1 files", line)
        (self.root / "link.md").symlink_to(self.root / "docs/a.md")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(line, "")
        self.assertIn("Plugin inputs must not contain symlinks.", found[0])
        self.assertIn("1 files", found[0])

    def test_the_real_plugin_is_inside_the_bounds(self):
        line, found = subject.snapshot_check(PLUGIN)
        self.assertEqual(found, [], line)


class CheckReportTests(unittest.TestCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = subject.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_corpus_and_snapshot_problems_exit_one_and_print_nothing_on_stdout(self):
        with (
            mock.patch.object(
                subject, "corpus_check", return_value=("", ["CORPUS: 9 bytes over"])
            ),
            mock.patch.object(
                subject, "snapshot_check", return_value=("", ["SNAPSHOT: 9 bytes in"])
            ),
        ):
            code, out, err = self.run_main("check", "--epic", "1")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("CORPUS: 9 bytes over", err)
        self.assertIn("SNAPSHOT: 9 bytes in", err)


def fixture_manifest(test, fixture):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    path = Path(directory.name) / "manifest.json"
    path.write_text(json.dumps(fixture.manifest), encoding="utf-8")
    return path


if __name__ == "__main__":
    unittest.main()
