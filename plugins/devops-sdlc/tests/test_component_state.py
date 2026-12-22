"""Exercise the component state against fixture repositories built at test time."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import runpy
import shutil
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
# The commit that first added the 0.2.0 plan (the release tag predates the plan).
PLAN_COMMIT = "0d7da7350218906a22c16dda53e8ec46842a4135"
WORKFLOW = REPOSITORY / ".github/workflows/devops-quality.yml"
FIXTURES_WORKFLOW = REPOSITORY / ".github/workflows/devops-k8s-fixtures.yml"
PREFIX = "plugins/devops-sdlc"
GIT_ENV = {
    **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def cutover_started():
    """True once a base component is rewritten while Epic 5 is not complete.

    Plan correction of Story 5.5 (AC8) and of Story 1.14: mid-cutover the additive-epic
    check legitimately reports every rewritten base component, so the real-tree tests
    assert that exact state instead of a clean pass. The rule itself stays unchanged.
    """
    rewritten = {
        path for path, state in subject.classify().items() if state == subject.REWRITTEN
    }
    return rewritten_in_plan(rewritten)


# Base components the 0.2.0 plan rewrites in place; any other rewrite is an accident.
PLANNED_REWRITES = frozenset(
    {
        "agents/ci-fixer.md",
        "agents/fr-nfr-reviewer.md",
        "agents/pr-comment-resolver.md",
        "agents/security-reviewer.md",
        "commands/do-sdlc-finish-pr.md",
        "commands/do-sdlc-implement.md",
        "commands/do-sdlc-issue.md",
        "commands/do-sdlc-plan.md",
        "commands/do-sdlc-qa.md",
        "commands/do-sdlc-review.md",
        "commands/do-sdlc-setup.md",
        "commands/do-sdlc.md",
        "skills/AI-AGENT-GUIDE.md",
        "skills/SKILL-DECISION-GUIDE.md",
        "skills/backup-recovery/SKILL.md",
        "skills/bmad-autonomous-planning/SKILL.md",
        "skills/cost-optimization/SKILL.md",
        "skills/drift-management/SKILL.md",
        "skills/environment-lifecycle/SKILL.md",
        "skills/evidence-and-coverage/SKILL.md",
        "skills/incident-response/SKILL.md",
        "skills/observability/SKILL.md",
        "skills/python-pulumi/SKILL.md",
        "skills/security-iam/SKILL.md",
    }
)


def rewritten_in_plan(rewritten):
    """True when some base component is rewritten and every rewrite is a planned one."""
    return bool(rewritten) and set(rewritten) <= PLANNED_REWRITES


def only_rewritten_problems(test, err):
    """Accept only the lines that the cutover legitimately produces mid-Epic 5.

    Plan correction of Stories 5.7 (AC6) and 5.8 (AC5): besides every rewritten base
    component, the additive-epic check reports the Epic 5 agents that these stories add
    on disk (declared in the manifest) while an earlier epic is checked. The rules of
    ``component_state.py`` stay unchanged.
    """
    lines = err.strip().splitlines()
    test.assertTrue(lines)
    # After Story 7.1 the seven retired components are gone from the tree, so an
    # earlier release point still requires them: that is the only missing component.
    retired = {
        f"missing required component: {entry['path']}"
        for entry in subject.load_manifest()["retiring"]
    }
    for line in lines:
        test.assertTrue(
            line in retired
            or line.startswith(
                ("rewritten base component: ", "component of epic 5 on disk at epic ")
            ),
            line,
        )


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
    "bounds": {"skills/new/SKILL.md": 34_000, "skills/wide/SKILL.md": 1_000},
    "deliverables": [
        {
            "path": "scripts/component_catalog.py",
            "kind": "script",
            "story": "8.5",
            "epic": 8,
        }
    ],
    "fixture_globs": ["tests/fixtures/**/*"],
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


class CutoverGateTests(unittest.TestCase):
    def test_only_a_planned_rewrite_counts_as_the_cutover_state(self):
        self.assertFalse(rewritten_in_plan(set()))
        self.assertTrue(rewritten_in_plan({"skills/python-pulumi/SKILL.md"}))
        self.assertFalse(
            rewritten_in_plan(
                {"skills/python-pulumi/SKILL.md", "skills/other/SKILL.md"}
            )
        )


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


class FixturesWorkflowRuntimeJobTests(unittest.TestCase):
    """Story 8.52: one job per runtime row, each with the timeout of its budget."""

    BUDGETS = {
        "r5-addons": ("R5", 25, "addon_proof.py run"),
        "r5-cluster": ("R5-cluster", 40, "addon_proof.py cluster"),
        "r6-datatier": ("R6", 25, "datatier_proof.py run"),
        "r7-pipeline": ("R7", 12, "pipeline_proof.py run"),
    }
    ORDER = ("k3d-smoke", "r5-addons", "r5-cluster", "r6-datatier", "r7-pipeline")

    def setUp(self):
        self.text = FIXTURES_WORKFLOW.read_text(encoding="utf-8")
        self.jobs = {}
        body = self.text.split("\njobs:\n", 1)[1]
        for name, block in re.findall(
            r"(?ms)^  ([a-z0-9-]+):\n(.*?)(?=^  [a-z0-9-]+:\n|\Z)", body
        ):
            self.jobs[name] = block

    def test_the_budgets_are_the_catalog_figures(self):
        import component_catalog

        self.assertEqual(self.BUDGETS["r5-addons"][1], component_catalog.R5_MINUTES)
        self.assertEqual(self.BUDGETS["r6-datatier"][1], component_catalog.R6_MINUTES)
        for key in ("r5-cluster", "r7-pipeline"):
            row, minutes, _ = self.BUDGETS[key]
            self.assertEqual(minutes, component_catalog.FIXED_MINUTES[row])

    def test_each_row_has_a_job_with_the_timeout_of_its_budget(self):
        for key, (row, minutes, command) in self.BUDGETS.items():
            job = self.jobs[key]
            self.assertIn(f"timeout-minutes: {minutes}\n", job, key)
            self.assertIn(f"ROW: {row}\n", job, key)
            self.assertIn(command, job, key)
        self.assertEqual(self.text.count("timeout-minutes:"), 2 + len(self.BUDGETS))

    def test_the_pipeline_job_downloads_no_promtool(self):
        # The rule unit tests belong to G6 in the static job; R7 never runs promtool.
        job = self.jobs["r7-pipeline"]
        self.assertNotIn("promtool", job)
        self.assertNotIn("prometheus.tgz", job)
        self.assertIn("promtool", self.jobs["static"])

    def test_the_proof_ends_inside_the_budget_and_never_reads_as_passed(self):
        for key, (row, minutes, _) in self.BUDGETS.items():
            job = self.jobs[key]
            match = re.search(r"PROOF_TIMEOUT_SECONDS: (\d+)", job)
            self.assertIsNotNone(match, key)
            seconds = int(match.group(1))
            self.assertGreater(seconds, 0, key)
            # The proof ends four minutes before the job budget; the kill grace and the
            # cluster cleanup run inside that margin.
            self.assertLessEqual(seconds, minutes * 60 - 240, key)
            self.assertIn("timeout --signal=TERM --kill-after=60", job, key)
            self.assertIn('echo "$ROW: not run (timeout)"', job, key)
            self.assertIn("exit 3", job, key)

    def test_the_rows_run_one_after_the_other_and_only_on_a_dispatch(self):
        for before, after in zip(self.ORDER, self.ORDER[1:]):
            self.assertRegex(self.jobs[after], rf"(?m)^    needs: {before}$")
        for key in self.BUDGETS:
            self.assertIn(
                "if: ${{ always() && github.event_name == 'workflow_dispatch' }}",
                self.jobs[key],
            )
        self.assertRegex(self.text, r"(?m)^  workflow_dispatch:$")

    def test_the_cluster_is_deleted_listed_and_the_measurement_printed(self):
        for key in self.BUDGETS:
            job = self.jobs[key]
            self.assertIn("addon_proof.py measure --ledger", job, key)
            self.assertIn('--mem-file "$MEM_FILE"', job, key)
            self.assertIn("k3d cluster delete", job, key)
            self.assertIn("clusters left:", job, key)
            self.assertEqual(job.count("if: always()"), 3, key)

    def proof_lines(self, job: str) -> list[tuple[str, list[str]]]:
        """The (script, arguments) of each plugin script call of a job, joined."""
        text = re.sub(r"\\\n\s*", " ", job)
        calls = re.findall(
            r"python3 -I plugins/devops-sdlc/scripts/(\w+)\.py ([^\n]+)", text
        )
        return [(name, args.split()) for name, args in calls]

    def test_every_script_call_parses_with_the_parser_of_its_script(self):
        import addon_proof
        import component_catalog
        import datatier_proof
        import pipeline_proof

        parsers = {
            "addon_proof": addon_proof._parser,
            "component_catalog": component_catalog._parser,
            "datatier_proof": datatier_proof._parser,
            "pipeline_proof": pipeline_proof._parser,
        }
        values = {
            "$SELECTION": "sel.json",
            "$PLATFORM": "platform",
            "$PROFILE": "profile.yml",
            "$GITHUB_RUN_ID": "1",
            "$CHANGES": "changes.txt",
            "$BASE_VERSIONS": "base.yaml",
            "$HEAD_VERSIONS": "head.yaml",
            "$LEDGER": "ledger.json",
            "$MEM_FILE": "mem.txt",
        }
        for key in self.BUDGETS:
            calls = self.proof_lines(self.jobs[key])
            self.assertGreaterEqual(len(calls), 3, key)
            for name, args in calls:
                argv = [values.get(a.strip('"'), a.strip('"')) for a in args]
                argv = [a for a in argv if a not in ("||", "status=1", ">")]
                if name == "component_catalog":
                    argv = argv[: argv.index("--root") + 2]
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    try:
                        parsers[name]().parse_args(argv)
                    except SystemExit:
                        self.fail(f"{key}: {name} {argv}: {err.getvalue()}")

    def test_the_addon_proof_run_names_the_files_of_its_versions(self):
        run = [
            a for n, a in self.proof_lines(self.jobs["r5-addons"]) if n == "addon_proof"
        ]
        self.assertIn("--base-versions", run[0])
        self.assertIn("--head-versions", run[0])
        self.assertNotIn("--diff", run[0])

    def test_the_default_platform_and_profile_exist_and_validate(self):
        import validate_profile

        defaults = dict(
            re.findall(
                r"(?m)^      (PLATFORM|PROFILE): (plugins/\S+)$",
                self.text,
            )
        )
        platform = REPOSITORY / defaults["PLATFORM"]
        profile = REPOSITORY / defaults["PROFILE"]
        self.assertTrue((platform / "Makefile").is_file())
        self.assertEqual(profile.parent, platform)
        loaded = validate_profile.load_profile(str(profile), platform)
        self.assertEqual(loaded["runner"], {"vcpu": 4, "memory_gb": 16})
        self.assertEqual(loaded["make"]["addon_proof"], "addon-proof")
        self.assertIn(
            "addon-proof:", (platform / "Makefile").read_text(encoding="utf-8")
        )

    def test_every_action_is_pinned_by_commit_and_every_download_by_digest(self):
        for ref in re.findall(r"(?m)^\s*-?\s*uses:\s*(\S+)", self.text):
            self.assertRegex(ref, r"@[0-9a-f]{40}$")
        self.assertEqual(
            self.text.count("curl -fsSL "), self.text.count("sha256sum -c -")
        )
        declared = dict(
            re.findall(r"(?m)^  ([A-Z0-9_]+_SHA256): ([0-9a-f]{64})$", self.text)
        )
        self.assertTrue(declared)
        # A direct download is checked, as the same file, against a declared digest.
        direct = re.findall(
            r'curl -fsSL -o "([^"]+)" "[^"]+"\n\s+'
            r'echo "\$([A-Z0-9_]+_SHA256)  ([^"]+)" \| sha256sum -c -',
            self.text,
        )
        self.assertTrue(direct)
        for name, variable, checked in direct:
            self.assertEqual(name, checked)
            self.assertIn(variable, declared)
        # The fetch helper checks the file it downloads with the digest it is given.
        helper = re.findall(
            r'curl -fsSL -o "(\$dl/\$3)" "\$1"\n\s+'
            r'echo "\$2  (\$dl/\$3)" \| sha256sum -c -',
            self.text,
        )
        self.assertEqual(len(helper), 1)
        # Each helper call pairs its URL with a declared digest used for that URL only.
        calls = re.findall(
            r'(?m)^\s+fetch "([^"]+)" "\$([A-Z0-9_]+_SHA256)" (\S+)$', self.text
        )
        self.assertTrue(calls)
        for _, variable, _ in calls:
            self.assertIn(variable, declared)
        self.assertEqual(len({v for _, v, _ in calls}), len(calls))
        self.assertEqual(len({u for u, _, _ in calls}), len(calls))
        self.assertEqual(len(direct) + len(helper), self.text.count("curl -fsSL "))
        for key in self.BUDGETS:
            self.assertNotRegex(self.jobs[key], r"\b\d+\.\d+\.\d+\b", key)

    def test_no_skill_holds_a_version_literal_of_the_pinned_tools(self):
        versions = re.findall(r"(?m)^  [A-Z0-9_]+_VERSION: v?(\S+)$", self.text)
        self.assertTrue(versions)
        for path in (PLUGIN / "skills").rglob("SKILL.md"):
            body = path.read_text(encoding="utf-8")
            for version in versions:
                self.assertNotIn(version, body, f"{path.name} holds {version}")


class ManifestTests(unittest.TestCase):
    def test_real_manifest_declares_the_planned_components(self):
        manifest = subject.load_manifest()
        by_epic = {}
        for entry in manifest["additions"]:
            by_epic.setdefault(entry["epic"], []).append(entry["kind"])
        self.assertEqual(by_epic[4], ["skill"] * 10)
        self.assertEqual(by_epic[5], ["agent"] * 6)
        self.assertEqual(by_epic[8], ["skill"] * 11)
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
        sizes = {epic: len(subject.required(epic)) for epic in range(1, 9)}
        self.assertEqual(
            sizes, {1: 31, 2: 31, 3: 31, 4: 41, 5: 58, 6: 58, 7: 51, 8: 52}
        )
        self.assertEqual(subject.required(5), subject.required(6))
        seven = subject.required(7)
        self.assertEqual(
            (
                sum(p.startswith("commands/") for p in seven),
                sum(p.startswith("agents/") for p in seven),
                sum(p.count("/") == 2 for p in seven if p.startswith("skills/")),
                sum(p.count("/") == 1 for p in seven if p.startswith("skills/")),
            ),
            (8, 10, 31, 2),
        )

    def test_epic_outside_one_to_eight_is_rejected(self):
        for epic in (0, 9):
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

    def test_new_files_inside_a_base_skill_directory_are_not_undeclared(self):
        fixture = Fixture(self)
        write(fixture.plugin, "skills/old/references/extra.md", "# extra\n")
        self.assertEqual(
            subject.undeclared(fixture.plugin, manifest=fixture.manifest), []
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
    "agents/ci-fixer.md": "agent",
    "agents/plain.md": "agent",
    "skills/security-iam/SKILL.md": "skill",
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
        (fixture.plugin / "agents/ci-fixer.md").unlink()
        for path in (
            "commands/do-sdlc.md",
            "skills/python-pulumi/SKILL.md",
            "agents/ci-fixer.md",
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
        (fixture.plugin / "agents/ci-fixer.md").unlink()
        self.assertEqual(
            self.problems(fixture),
            {"unchanged": {}, "pinned": {}, "escalated": []},
        )

    def test_an_unchanged_skill_that_lost_its_needle_fails_with_atomic_reservation(
        self,
    ):
        path = "skills/security-iam/SKILL.md"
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
        code, out, err = self.run_main("check", "--epic", "1")
        if cutover_started():
            self.assertEqual((code, out), (1, ""))
            only_rewritten_problems(self, err)
            return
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
        lifted_eight = any(
            (subject.PLUGIN / e["path"]).is_file()
            for e in subject.load_manifest()["deliverables"]
        )
        ceiling = 746000 if lifted_eight else 460000 if lifted else 326104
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
        if cutover_started():
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            only_rewritten_problems(self, result.stderr)
            return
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
        self.assertEqual(raised.exception.code, 1 if cutover_started() else 0)

    def test_epic_outside_the_range_is_rejected_by_the_parser(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            subject.main(["check", "--epic", "9"])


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
        self.assertEqual(subject.corpus_ceiling(8, empty, MANIFEST), 326_104)
        self.assertEqual(subject.corpus_ceiling(5, empty, MANIFEST), 878_000)
        self.assertEqual(subject.corpus_ceiling(6, empty, MANIFEST), 878_000)
        self.assertEqual(subject.corpus_ceiling(7, empty, MANIFEST), 816_000)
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
        self.assertIn("ceiling 878000", found[0])
        self.assertIn("Plugin context exceeds the evaluation limit", found[0])
        self.assertIn("ADR-38", found[0])

    def test_the_loader_cap_is_the_adr_46_constant(self):
        self.assertEqual(self.adapter.MAX_CONTEXT, 890_000)

    def test_every_constant_is_pinned_to_the_adr_46_figure(self):
        self.assertEqual(
            (
                subject.BASE_CORPUS,
                subject.ADDITIVE_CORPUS,
                subject.EPIC8_CORPUS,
                subject.PEAK_CORPUS,
                subject.FINAL_CORPUS,
                subject.SESSION_BUDGET,
                subject.EXPLICIT_CONTEXT_TOKENS,
                subject.BYTES_PER_TOKEN,
            ),
            (326_104, 460_000, 746_000, 878_000, 816_000, 540_000, 300_000)
            + ((5.1, 4.0, 3.0),),
        )
        self.assertEqual(subject.SESSION_BUDGET, self.adapter.SESSION_CEILING)
        self.assertLessEqual(subject.PEAK_CORPUS + 8_000, self.adapter.MAX_CONTEXT)
        self.assertEqual(
            subject.EPIC8_CORPUS - subject.ADDITIVE_CORPUS,
            subject.PEAK_CORPUS - 592_000,
        )

    def test_any_epic_8_deliverable_lifts_the_additive_line_to_746000(self):
        root = corpus_tree(self, 600_000, skill=True)
        line, found = subject.corpus_check(4, root, MANIFEST)
        self.assertEqual(line, "")
        self.assertIn("ceiling 460000", found[0])
        self.assertIn("ADR-46", found[0])
        write(root, "scripts/component_catalog.py", "x")
        for epic in (1, 4, 8):
            self.assertEqual(subject.corpus_ceiling(epic, root, MANIFEST), 746_000)
        line, found = subject.corpus_check(4, root, MANIFEST)
        self.assertEqual(found, [])
        self.assertIn("ceiling 746000", line)

    def test_a_tree_of_627604_bytes_loads_and_ceilings_hold_exactly(self):
        root = corpus_tree(self, 627_604, skill=True)
        write(root, "scripts/component_catalog.py", "x")
        self.assertEqual(subject.corpus_check(4, root, MANIFEST)[1], [])
        exact = corpus_tree(self, 746_000, skill=True)
        write(exact, "scripts/component_catalog.py", "x")
        self.assertEqual(subject.corpus_check(4, exact, MANIFEST)[1], [])
        over = corpus_tree(self, 746_001, skill=True)
        write(over, "scripts/component_catalog.py", "x")
        found = subject.corpus_check(4, over, MANIFEST)[1]
        self.assertIn("headroom -1", found[0])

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
        self.assertIn(f"in {self.judge.MAX_FILES + 1} files", line)
        self.assertIn(f"in {self.judge.MAX_FILES + 1} files", found[0])
        self.assertIn("Plugin inputs exceed assessment bounds.", found[0])

    def test_bytes_exactly_at_the_limit_pass_and_one_byte_more_fails(self):
        limit = self.judge.MAX_SNAPSHOT_BYTES
        each = self.judge.MAX_FILE_BYTES
        full, rest = divmod(limit, each)
        for index in range(full):
            (self.root / f"{index}.bin").write_bytes(b"a" * each)
        (self.root / "last.bin").write_bytes(b"a" * rest)
        files = full + 1
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertIn(f"{limit} bytes in {files} files", line)
        self.assertTrue(line.endswith("headroom 0"))
        (self.root / "last.bin").write_bytes(b"a" * (rest + 1))
        line, found = subject.snapshot_check(self.root)
        self.assertIn(f"{limit + 1} bytes in {files} files", line)
        self.assertIn(f"{limit + 1} bytes in {files} files", found[0])
        self.assertIn(f"limits {limit} and {self.judge.MAX_FILES}", found[0])

    def test_a_symlink_fails_and_caches_are_not_counted(self):
        write(self.root, "docs/a.md", "a")
        write(self.root, "__pycache__/skipped.pyc", "zzzz")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertIn("1 bytes in 1 files", line)
        (self.root / "link.md").symlink_to(self.root / "docs/a.md")
        line, found = subject.snapshot_check(self.root)
        self.assertTrue(line.startswith("SNAPSHOT: "))
        self.assertIn("Plugin inputs must not contain symlinks.", found[0])
        self.assertIn("1 files", found[0])

    def test_the_top_level_evals_are_not_counted_and_nested_ones_are(self):
        write(self.root, "evals/trigger/case/prompt.md", "zzzz")
        write(self.root, "skills/a/evals/hidden.md", "bb")
        line, found = subject.snapshot_check(self.root)
        self.assertEqual(found, [])
        self.assertIn("2 bytes in 1 files", line)
        self.assertEqual(
            list(self.judge.plugin_snapshot(self.root)), ["skills/a/evals/hidden.md"]
        )

    def test_a_top_level_evals_link_still_fails(self):
        write(self.root, "docs/a.md", "a")
        (self.root / "evals").symlink_to(self.root / "docs")
        line, found = subject.snapshot_check(self.root)
        self.assertIn("Plugin inputs must not contain symlinks.", found[0])

    def test_the_real_plugin_is_inside_the_bounds(self):
        line, found = subject.snapshot_check(PLUGIN)
        self.assertEqual(found, [], line)


AUTHORING = PLUGIN.parents[1] / "specs/autonomous/2026-12-22-plugin-evals/authoring.md"
BLOCK = re.compile(r"^[ \t]*for name in .*?^[ \t]*done$", re.MULTILINE | re.DOTALL)


def exclude_lists(text):
    """Each `for name in ...; done` block, as its words without the indentation."""
    return [block.split() for block in BLOCK.findall(text)]


class GitExcludeListTests(unittest.TestCase):
    def test_every_scaffold_with_a_repository_copies_the_authoring_list(self):
        expected = exclude_lists(AUTHORING.read_text(encoding="utf-8"))
        self.assertEqual(len(expected), 1)
        scaffolds = [
            path
            for path in sorted(PLUGIN.glob("evals/*/*/fixture.sh"))
            if "git init" in path.read_text(encoding="utf-8")
        ]
        self.assertTrue(scaffolds)
        for path in scaffolds:
            with self.subTest(case=path.parent.name):
                self.assertEqual(
                    exclude_lists(path.read_text(encoding="utf-8")), expected
                )


class CheckReportTests(unittest.TestCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = subject.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_corpus_and_snapshot_problems_exit_one_and_print_nothing_on_stdout(self):
        with (
            mock.patch.object(
                subject,
                "measure_corpus",
                return_value=(0, "", ["CORPUS: 9 bytes over"]),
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


def write_manifest(test, data):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    path = Path(directory.name) / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class Epic8ManifestTests(unittest.TestCase):
    def test_real_manifest_declares_bounds_deliverables_and_fixture_globs_once(self):
        manifest = subject.load_manifest()
        self.assertEqual(
            manifest["bounds"],
            {
                "skills/contabo-hosting/SKILL.md": 25_000,
                "skills/k3s-cluster/SKILL.md": 17_000,
                "skills/cluster-operations/SKILL.md": 22_000,
                "skills/cloudflare-edge/SKILL.md": 23_000,
                "skills/edge-gateway/SKILL.md": 12_500,
                "skills/gitops-platform/SKILL.md": 14_000,
                "skills/observability-stack/SKILL.md": 24_000,
                "skills/alert-path/SKILL.md": 15_500,
                "skills/postgres-platform/SKILL.md": 18_000,
                "skills/messaging-and-cache/SKILL.md": 12_500,
                "skills/infrastructure-best-practices/SKILL.md": 7_000,
                "skills/helm-chart-conventions/SKILL.md": 34_000,
                "skills/progressive-delivery/SKILL.md": 25_500,
                "skills/feature-flags/SKILL.md": 20_500,
                "skills/supply-chain/SKILL.md": 32_500,
                "skills/local-stack/SKILL.md": 20_000,
                "skills/gitops-promotion/SKILL.md": 17_000,
            },
        )
        kinds = {}
        for entry in manifest["deliverables"]:
            kinds.setdefault(entry["kind"], []).append(entry["path"])
        self.assertEqual(set(kinds), {"script", "test", "contract", "notices"})
        self.assertIn("scripts/component_catalog.py", kinds["script"])
        self.assertEqual(kinds["notices"], ["THIRD_PARTY_NOTICES.md"])
        self.assertEqual(len(kinds["contract"]), 3)
        self.assertTrue(manifest["fixture_globs"])
        for folder in ("drill-samples", "seaweedfs", "webhook-receiver"):
            self.assertIn(f"tests/fixtures/{folder}/**/*", manifest["fixture_globs"])

    def test_deliverable_of_another_epic_duplicate_or_stray_bound_is_rejected(self):
        item = {"path": "scripts/x.py", "kind": "script", "story": "8.5", "epic": 8}
        cases = (
            {"deliverables": [{**item, "epic": 4}]},
            {"deliverables": [item, item]},
            {"deliverables": [{**item, "path": "skills/new/SKILL.md"}]},
            {"bounds": {"skills/ghost/SKILL.md": 1}},
        )
        for extra in cases:
            data = {"additions": MANIFEST["additions"], "retiring": [], **extra}
            with (
                self.subTest(extra=extra),
                self.assertRaises(subject.ComponentStateError),
            ):
                subject.load_manifest(write_manifest(self, data))

    def test_the_manifest_without_epic_8_keys_still_loads(self):
        data = {"additions": [], "retiring": []}
        self.assertEqual(subject.load_manifest(write_manifest(self, data)), data)

    def test_required_eight_is_required_four_plus_the_eleven_skills(self):
        four, eight = subject.required(4), subject.required(8)
        eleven = {
            e["path"] for e in subject.load_manifest()["additions"] if e["epic"] == 8
        }
        self.assertEqual(len(eleven), 11)
        self.assertEqual(set(eight), set(four) | eleven)
        for epic in (5, 6, 7):
            self.assertTrue(eleven <= set(subject.required(epic)))
        self.assertFalse(eleven & set(four))

    def test_the_epoch_order_ranks_eight_between_four_and_five(self):
        self.assertEqual(
            sorted(subject.RANK, key=subject.RANK.get), [1, 2, 3, 4, 8, 5, 6, 7]
        )


class Epic8CheckTests(unittest.TestCase):
    def run_main(self, fixture, *argv):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(subject, "MANIFEST", fixture_manifest(self, fixture)),
            mock.patch.object(subject, "landing_report", return_value=("", [])),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = subject.main([*argv, "--root", str(fixture.plugin)])
        return code, out.getvalue(), err.getvalue()

    def complete(self):
        fixture = Fixture(self)
        write(fixture.plugin, "skills/new/SKILL.md", "# new\n")
        write(fixture.plugin, "skills/wide/SKILL.md", "# wide\n")
        return fixture

    def test_epic_8_prints_corpus_skills_snapshot_tokens_and_fixtures(self):
        fixture = self.complete()
        write(fixture.plugin, "tests/fixtures/a.txt", "abc")
        code, out, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        count = len(subject.required(8, fixture.plugin, manifest=fixture.manifest))
        self.assertEqual(lines[0], f"OK epic 8: {count} required components present")
        self.assertRegex(lines[1], r"^CORPUS: \d+ bytes over \d+ components, ceiling")
        self.assertRegex(lines[2], r"^SNAPSHOT: ")
        self.assertIn("SKILL new: 6 bytes, bound 12500", lines)
        self.assertRegex(out, r"SKILL old: \d+ bytes, bound none")
        self.assertIn("SKILL wide: 7 bytes, bound 1000", lines)
        size = int(re.match(r"CORPUS: (\d+)", lines[1]).group(1))
        self.assertIn(
            f"TOKENS: {-(-size * 10 // 51)} at 5.1 bytes per token, "
            f"{-(-size // 4)} at 4.0 bytes per token, "
            f"{-(-size // 3)} at 3.0 bytes per token",
            lines,
        )
        self.assertEqual(
            lines[-1], "FIXTURES: 3 bytes in 1 files, limits 600000 and 120"
        )

    def test_lower_epics_print_the_three_lines_only(self):
        fixture = self.complete()
        code, out, _ = self.run_main(fixture, "check", "--epic", "4")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 3)

    def test_epic_8_exits_one_when_a_later_epic_component_is_on_disk(self):
        fixture = self.complete()
        write(fixture.plugin, "agents/later.md", "# later\n")
        code, out, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual(code, 1)
        self.assertIn("TOKENS: ", out)
        self.assertIn("component of epic 5 on disk at epic 8: agents/later.md", err)

    def test_a_skill_one_byte_over_its_bound_names_the_skill_and_the_bound(self):
        fixture = self.complete()
        write(fixture.plugin, "skills/wide/SKILL.md", "x" * 1_000)
        self.assertEqual(self.run_main(fixture, "check", "--epic", "8")[0], 0)
        write(fixture.plugin, "skills/wide/SKILL.md", "x" * 1_001)
        code, out, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual(code, 1)
        self.assertIn("skill wide: 1001 bytes is over its bound of 1000 bytes", err)
        for prefix in ("CORPUS: ", "SKILL wide: 1001 bytes, bound 1000", "SNAPSHOT: "):
            self.assertIn(prefix, out)
        for prefix in ("TOKENS: ", "FIXTURES: "):
            self.assertIn(prefix, out)
        self.assertNotIn("OK epic", out)

    def test_a_corpus_over_the_ceiling_still_reports_every_measurement_at_epic_8(self):
        fixture = self.complete()
        with mock.patch.object(
            subject,
            "measure_corpus",
            return_value=(900_000, "CORPUS: 900000 bytes over 1 components", ["over"]),
        ):
            code, out, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual((code, err), (1, "over\n"))
        self.assertIn("CORPUS: 900000 bytes", out)
        self.assertIn("300000 at 3.0 bytes per token", out)

    def test_an_extended_skill_of_34000_bytes_passes_epic_4_with_a_deliverable(self):
        fixture = Fixture(self)
        write(fixture.plugin, "skills/new/SKILL.md", "x" * 34_000)
        code, _, err = self.run_main(fixture, "check", "--epic", "4")
        self.assertEqual(code, 1)
        self.assertIn("skill new: 34000 bytes is over its bound of 12500", err)
        write(fixture.plugin, "scripts/component_catalog.py", "x")
        code, out, err = self.run_main(fixture, "check", "--epic", "4")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ceiling 746000", out)
        write(fixture.plugin, "skills/new/SKILL.md", "x" * 34_001)
        self.assertEqual(self.run_main(fixture, "check", "--epic", "4")[0], 1)

    def test_fixtures_above_120_files_or_600000_bytes_exit_one_with_both_counts(self):
        fixture = self.complete()
        for index in range(120):
            write(fixture.plugin, f"tests/fixtures/{index}.txt", "a")
        code, out, _ = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual(code, 0)
        self.assertIn("FIXTURES: 120 bytes in 120 files", out)
        write(fixture.plugin, "tests/fixtures/extra.txt", "a")
        code, out, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual(code, 1)
        self.assertIn("FIXTURES: 121 bytes in 121 files, limits 600000 and 120", out)
        self.assertIn("FIXTURES: 121 bytes in 121 files, limits 600000 and 120", err)
        for index in range(121):
            (
                fixture.plugin
                / f"tests/fixtures/{index if index < 120 else 'extra'}.txt"
            ).unlink()
        write(fixture.plugin, "tests/fixtures/big.bin", "a" * 600_000)
        self.assertEqual(self.run_main(fixture, "check", "--epic", "8")[0], 0)
        write(fixture.plugin, "tests/fixtures/big.bin", "a" * 600_001)
        code, _, err = self.run_main(fixture, "check", "--epic", "8")
        self.assertEqual(code, 1)
        self.assertIn("FIXTURES: 600001 bytes in 1 files", err)


class LandingTests(unittest.TestCase):
    """Story 8.53: the landing counts of ``check --epic 8`` (FR-72, FR-42, NFR-22)."""

    def test_the_real_tree_lands_with_31_skills_and_37_of_37_components(self):
        data = subject.load_manifest()
        line, found = subject.landing_report(subject.PLUGIN, data)
        self.assertEqual(found, [])
        self.assertEqual(
            line,
            "LANDING: 31 skill folders, 37 of 37 components covered, "
            "10 scripts and 14 test modules of Epic 8",
        )
        code = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "check", "--epic", "8"],
            capture_output=True,
            text=True,
            check=False,
        )
        if cutover_started():
            self.assertEqual(code.returncode, 1)
            only_rewritten_problems(self, code.stderr)
            return
        self.assertEqual((code.returncode, code.stderr), (0, ""))
        self.assertIn(line, code.stdout)

    def test_the_71_story_ids_of_the_0_2_0_plan_are_all_present_and_unique(self):
        text = (
            subject.PLUGIN.parents[1]
            / "specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/epics.md"
        ).read_text(encoding="utf-8")
        ids = re.findall(r"^### Story ([0-9]+\.[0-9]+):", text, re.M)
        self.assertEqual(len(ids), 71)
        self.assertEqual(len(set(ids)), 71)
        for epic in range(1, 8):
            self.assertTrue(any(i.startswith(f"{epic}.") for i in ids), epic)

    def test_no_0_2_0_story_id_changed_or_vanished_against_the_plan_commit(self):
        # The first plan commit holds the 0.2.0 epics.md; the release tag predates it.
        rel = "specs/autonomous/2026-11-29-devops-sdlc-k8s-rewrite/epics.md"
        pattern = r"^### Story ([0-9]+\.[0-9]+):"
        repo = subject.PLUGIN.parents[1]
        try:
            old = subject.git(repo, "show", f"{PLAN_COMMIT}:{rel}")
        except subject.ComponentStateError:
            if os.environ.get("CI"):
                raise
            self.skipTest("the plan commit is not in this clone (shallow or archive)")
        now = (repo / rel).read_text(encoding="utf-8")
        before = set(re.findall(pattern, old, re.M))
        self.assertEqual(len(before), 71)
        self.assertLessEqual(before, set(re.findall(pattern, now, re.M)))

    def test_the_manifest_splits_the_skills_as_the_plan_says(self):
        data = subject.load_manifest()
        by_epic = {4: 0, 8: 0}
        for entry in data["additions"]:
            if entry["path"].startswith("skills/") and entry["epic"] in by_epic:
                by_epic[entry["epic"]] += 1
        self.assertEqual(by_epic, {4: 10, 8: 11})

    def test_a_missing_skill_script_or_test_module_fails_naming_it(self):
        data = copy.deepcopy(subject.load_manifest())
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            shutil.copytree(subject.PLUGIN / "skills", root / "skills")
            shutil.copytree(subject.PLUGIN / "contract", root / "contract")
            found = subject.landing_deliverable_problems(root, data)
            self.assertIn("landing: missing Epic 8 script: scripts/mcp_guard.py", found)
            self.assertIn(
                "landing: missing Epic 8 test: tests/test_mcp_guard.py", found
            )
            shutil.rmtree(root / "skills" / "k3s-cluster")
            found = subject.landing_skill_problems(root, data)
            self.assertEqual(
                found,
                [
                    "landing: 30 skill folders counted for total, expected 31",
                    "landing: 10 skill folders counted for epic8, expected 11",
                ],
            )
            back = root / "skills" / ("state" + "-migration")
            back.mkdir()
            (back / "SKILL.md").write_text("---\nname: back\n---\n", encoding="utf-8")
            found = subject.landing_skill_problems(root, data)
            self.assertIn("the retiring skills leave together", found[0])
            self.assertIn("are gone", found[0])
            self.assertNotIn(back.name, found[0])
            shutil.rmtree(back)
            covered, total, found = subject.landing_coverage(root)
            self.assertEqual((covered, total), (37 - len(found), 37))
            self.assertTrue(found)
            self.assertTrue(all(line.startswith("landing: C-") for line in found))

    def test_a_declared_count_that_differs_from_the_plan_fails(self):
        data = copy.deepcopy(subject.load_manifest())
        data["deliverables"] = [e for e in data["deliverables"] if e["kind"] != "test"]
        found = subject.landing_deliverable_problems(subject.PLUGIN, data)
        self.assertEqual(
            found, ["landing: the manifest declares 0 Epic 8 test files, expected 14"]
        )

    def test_a_catalog_that_cannot_be_read_or_has_a_wrong_count_fails(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            self.assertEqual(subject.landing_coverage(root)[:2], (0, 0))
            (root / "contract").mkdir()
            (root / "contract" / "component-catalog.yml").write_text(
                "components:\n- id: C-01\n  owning_skill: ghost\n", encoding="utf-8"
            )
            covered, total, found = subject.landing_coverage(root)
            self.assertEqual((covered, total), (0, 1))
            self.assertEqual(found, ["landing: C-01 has no owning skill file ghost"])
            line, found = subject.landing_report(root, subject.load_manifest())
            self.assertIn("landing: the catalog lists 1 components, expected 37", found)
            self.assertIn("0 of 1 components covered", line)
            self.assertIn("0 scripts and 0 test modules of Epic 8", line)

    def test_a_duplicated_or_unknown_component_id_is_not_counted_as_covered(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "contract").mkdir()
            (root / "contract" / "component-catalog.yml").write_text(
                "components:\n- id: C-01\n  owning_skill: a\n"
                "- id: C-01\n  owning_skill: a\n- id: C-99\n  owning_skill: a\n",
                encoding="utf-8",
            )
            (root / "skills" / "a").mkdir(parents=True)
            (root / "skills" / "a" / "SKILL.md").write_text(
                "### C-01 x\n", encoding="utf-8"
            )
            covered, total, found = subject.landing_coverage(root)
            self.assertEqual((covered, total), (1, 3))
            self.assertEqual(
                found,
                [
                    "landing: C-01 is listed more than once in the catalog",
                    "landing: C-99 is not a component of the catalog range",
                ],
            )

    def test_a_malformed_catalog_id_is_a_finding_and_not_a_crash(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "contract").mkdir()
            (root / "contract" / "component-catalog.yml").write_text(
                "components:\n- id: 7\n  owning_skill: a\n"
                "- id: C-01\n  owning_skill: 7\n",
                encoding="utf-8",
            )
            covered, total, found = subject.landing_coverage(root)
            self.assertEqual((covered, total), (0, 2))
            self.assertEqual(len(found), 2)
            self.assertTrue(all("malformed id or owner" in line for line in found))

    def test_a_component_with_two_sections_in_its_skill_fails(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "contract").mkdir()
            (root / "contract" / "component-catalog.yml").write_text(
                "components:\n- id: C-01\n  owning_skill: a\n", encoding="utf-8"
            )
            (root / "skills" / "a").mkdir(parents=True)
            (root / "skills" / "a" / "SKILL.md").write_text(
                "### C-01 x\n### C-01 x\n", encoding="utf-8"
            )
            found = subject.landing_coverage(root)[2]
            self.assertEqual(found, ["landing: C-01 has 2 sections in a"])


class BudgetTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "plugin"
        self.scratch = Path(directory.name)

    def pad(self, relative, size):
        header = f"\n--- {relative} ---\n"
        write(self.root, relative, pad_body(size, header))

    def selection(self, data):
        path = self.scratch / "selection.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def run_budget(self, selection, *extra, role="platform-planner"):
        out, err = io.StringIO(), io.StringIO()
        argv = ["budget", "--role", role, "--selection", str(selection)]
        argv += ["--root", str(self.root), *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = subject.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_the_report_has_bytes_tokens_at_three_rates_and_the_window_share(self):
        self.pad("commands/do.md", 225_000)
        code, out, err = self.run_budget(self.selection({"command": "commands/do.md"}))
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual(
            lines[0],
            "BUDGET platform-planner: 225000 bytes composed, ceiling 540000, "
            "headroom 315000",
        )
        self.assertEqual(
            lines[1],
            "TOKENS: 44118 at 5.1 bytes per token, 56250 at 4.0 bytes per token, "
            "75000 at 3.0 bytes per token",
        )
        self.assertEqual(
            lines[2],
            "WINDOW: share of 300000 tokens 14.7 percent at 5.1, 18.8 percent at "
            "4.0, 25.0 percent at 3.0",
        )

    def test_exactly_540000_passes_and_540001_fails(self):
        self.pad("commands/do.md", 540_000)
        selection = self.selection({"command": "commands/do.md"})
        self.assertEqual(self.run_budget(selection)[0], 0)
        self.pad("commands/do.md", 540_001)
        code, out, err = self.run_budget(selection)
        self.assertEqual(code, 1)
        self.assertIn("BUDGET platform-planner: 540001 bytes composed", out)
        self.assertIn("per-session ceiling of 540000 bytes (ADR-46)", err)

    def test_the_prompt_text_counts_toward_the_ceiling(self):
        self.pad("commands/do.md", 400_000)
        selection = self.selection({"command": "commands/do.md"})
        prompt = self.scratch / "prompt.txt"
        prompt.write_text("p" * 140_000, encoding="utf-8")
        self.assertEqual(self.run_budget(selection, "--prompt-file", str(prompt))[0], 0)
        prompt.write_text("p" * 140_001, encoding="utf-8")
        code, out, _ = self.run_budget(selection, "--prompt-file", str(prompt))
        self.assertEqual(code, 1)
        self.assertIn("540001 bytes composed", out)

    def test_the_whole_corpus_fails_and_a_two_layer_run_passes(self):
        self.pad("commands/do.md", 10_000)
        for name, size in (("a", 215_000), ("b", 340_000), ("c", 325_000)):
            self.pad(f"skills/{name}/SKILL.md", size)
        two = self.selection({"command": "commands/do.md", "skills": ["a"]})
        self.assertEqual(self.run_budget(two)[0], 0)
        whole = self.selection({"command": "commands/do.md", "skills": ["a", "b", "c"]})
        code, out, _ = self.run_budget(whole)
        self.assertEqual(code, 1)
        self.assertIn("890000 bytes composed", out)

    def test_usage_errors_exit_two(self):
        self.pad("commands/do.md", 100)
        good = self.selection({"command": "commands/do.md"})
        missing = self.scratch / "absent"
        cases = (
            (good, "--prompt-file", str(missing)),
            (missing,),
            (self.selection({"skills": ["ghost"]}),),
            (self.selection(["not", "an", "object"]),),
        )
        for case in cases:
            with self.subTest(case=case):
                code, out, err = self.run_budget(*case)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("usage:", err)
        broken = self.scratch / "broken.json"
        broken.write_text("{", encoding="utf-8")
        self.assertEqual(self.run_budget(broken)[0], 2)

    def test_oversized_inputs_and_dynamic_expansion_are_usage_errors(self):
        self.pad("commands/do.md", 100)
        good = self.selection({"command": "commands/do.md"})
        big = self.scratch / "big.txt"
        big.write_text("p" * 2_000_001, encoding="utf-8")
        code, out, err = self.run_budget(good, "--prompt-file", str(big))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage:", err)
        oversized = self.scratch / "big.json"
        oversized.write_text('"' + "s" * 2_000_001 + '"', encoding="utf-8")
        self.assertEqual(self.run_budget(oversized)[0], 2)
        write(self.root, "commands/shell.md", "run !" + "`" + "ls" + "`\n")
        code, out, err = self.run_budget(
            self.selection({"command": "commands/shell.md"})
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn("dynamic shell prompt expansion", err)

    def test_missing_required_options_are_rejected_by_the_parser(self):
        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            subject.main(["budget", "--role", "x"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
