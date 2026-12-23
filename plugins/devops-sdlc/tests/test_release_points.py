"""Release-point check: no 0.1.0 command or agent refers to changed skill content.

A release point of the 0.1.x line is releasable only when every command and agent
that is unchanged since the base ref still means what it meant, so a skill that
existed at the base ref must not be changed or deleted while one of them names it, and
no command may name a skill that does not exist (Story 4.2, ADR-25, A10). With
``RELEASE_POINT=1`` and ``RELEASE_EPIC=<n>`` the real tree must also pass the
changed-skill rule and have every manifest component of that epic or an
earlier one, through ``component_state.py``. The base is
``RELEASE_BASE`` or the tag ``devops-sdlc-v0.1.0``, then commit ``41858fd``; when no
base resolves the test fails instead of skipping.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "tests"))
import component_state  # noqa: E402

GIT_IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
PATH_REFERENCE = re.compile(r"(?<!\.claude/)(?<![\w-])skills/([a-z0-9][a-z0-9-]*)/")
SKILL_WORD = re.compile(
    r"`([a-z0-9][a-z0-9-]*)` skill\b|\bskill `([a-z0-9][a-z0-9-]*)`"
)


def skill_words(text: str) -> list[str]:
    return [a or b for a, b in SKILL_WORD.findall(text)]


def skill_of(path: str) -> str | None:
    parts = path.split("/")
    return parts[1] if parts[0] == "skills" and len(parts) > 2 else None


def named_skills(text: str, known: set[str]) -> set[str]:
    """Skills a prompt file names: by path, as a `name` skill, or by a backticked name,
    or, for a hyphenated name, as a bare token-bounded word.

    A path under a consumer ``.claude/`` folder is not a plugin skill reference.
    """
    named = set(PATH_REFERENCE.findall(text)) | set(skill_words(text))
    for name in known:
        if f"`{name}`" in text:
            named.add(name)
        elif "-" in name and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text):
            named.add(name)
    return named


def referenced_skill_problems(root: pathlib.Path, base: str | None = None) -> list[str]:
    """Findings of the changed-skill and missing-skill rules on one plugin tree."""
    ref = base or component_state.resolve_base(root)
    states = component_state.classify(root, ref)
    in_base = {skill_of(path) for path in component_state.base_files(root, ref)} - {
        None
    }
    on_disk = {
        skill_of(path) for path, state in states.items() if state != "retired"
    } - {None}
    # A file added to, rewritten in or deleted from a base skill folder changes it.
    changed = {
        skill_of(path)
        for path, state in states.items()
        if skill_of(path) in in_base and state in ("added", "rewritten", "retired")
    }
    known = in_base | on_disk
    found = []
    for path, state in sorted(states.items()):
        kind = component_state.kind_of(path)
        if kind not in ("command", "agent") or state == "retired":
            continue
        text = (root / path).read_text(encoding="utf-8")
        names = named_skills(text, known)
        if state == "unchanged":
            found += [
                f"{path}: {name} changed or deleted since the base ref"
                for name in sorted(names & changed)
            ]
        if kind == "command":
            found += [
                f"{path}: {name} does not exist"
                for name in sorted(names - on_disk)
                if name in PATH_REFERENCE.findall(text) + skill_words(text)
            ]
    return found


def release_problems(
    root: pathlib.Path, epic: int, base: str | None = None, manifest=None
):
    """Missing, undeclared or too-early components of a release point."""
    ref = base or component_state.resolve_base(root)
    return component_state.problems(epic, root, ref, manifest)


def make_repository(files: dict[str, str]) -> pathlib.Path:
    """A temporary git repository whose first commit is the tagged base."""
    directory = pathlib.Path(tempfile.mkdtemp())
    component_state.git(directory, "init", "-q")
    write(directory, files)
    commit(directory, "base")
    component_state.git(directory, *GIT_IDENTITY, "tag", component_state.BASE_TAG)
    return directory


def write(root: pathlib.Path, files: dict[str, str | None]) -> None:
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def commit(root: pathlib.Path, message: str) -> str:
    component_state.git(root, "add", "-A")
    component_state.git(root, *GIT_IDENTITY, "commit", "-q", "-m", message)
    return component_state.git(root, "rev-parse", "HEAD").strip()


BASE_FILES = {
    "commands/do-one.md": "Run the skill skills/alpha/SKILL.md first.\n",
    "agents/worker.md": "Load the `beta` skill before acting.\n",
    "skills/alpha/SKILL.md": "alpha text\n",
    "skills/beta/SKILL.md": "beta text\n",
    "skills/gamma/SKILL.md": "gamma text\n",
    "skills/theta/SKILL.md": "theta text\n",
    "skills/zeta/SKILL.md": "zeta text\n",
    "commands/do-three.md": "Apply `theta` here.\n",
    "skills/iota-kappa/SKILL.md": "iota text\n",
    "agents/guide.md": "Use iota-kappa for guidance, not iota-kappa-reviewer.\n",
    "commands/do-four.md": "Take the zeta approach.\n",
}


class ReferenceRuleTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(component_state.BASE_ENV, None)

    def repository(self, **changes):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        write(root, changes)
        return root

    def test_unchanged_tree_has_no_findings(self):
        self.assertEqual(referenced_skill_problems(self.repository()), [])

    def test_a_changed_skill_named_by_an_unchanged_command_fails(self):
        root = self.repository(**{"skills/alpha/SKILL.md": "alpha changed\n"})
        self.assertEqual(
            referenced_skill_problems(root),
            ["commands/do-one.md: alpha changed or deleted since the base ref"],
        )

    def test_a_changed_skill_named_by_an_unchanged_agent_fails(self):
        root = self.repository(**{"skills/beta/SKILL.md": "beta changed\n"})
        self.assertEqual(
            referenced_skill_problems(root),
            ["agents/worker.md: beta changed or deleted since the base ref"],
        )

    def test_a_deleted_skill_named_by_an_unchanged_agent_fails(self):
        root = self.repository(**{"skills/beta/SKILL.md": None})
        found = referenced_skill_problems(root)
        self.assertIn(
            "agents/worker.md: beta changed or deleted since the base ref", found
        )

    def test_a_file_changed_inside_a_skill_folder_counts(self):
        root = self.repository(**{"skills/alpha/extra.md": "new reference file\n"})
        self.assertEqual(len(referenced_skill_problems(root)), 1)
        write(root, {"skills/alpha/extra.md": None})
        self.assertEqual(referenced_skill_problems(root), [])
        write(root, {"skills/alpha/SKILL.md": "alpha changed\n"})
        self.assertEqual(len(referenced_skill_problems(root)), 1)

    def test_a_consumer_skill_path_is_not_a_plugin_skill_reference(self):
        root = self.repository(
            **{"commands/do-one.md": "Read .claude/skills/zeta/SKILL.md of the repo.\n"}
        )
        self.assertEqual(referenced_skill_problems(root), [])

    def test_a_bare_common_word_is_not_a_reference(self):
        root = self.repository(**{"skills/zeta/SKILL.md": "zeta changed\n"})
        self.assertEqual(referenced_skill_problems(root), [])

    def test_a_bare_hyphenated_name_is_a_reference(self):
        root = self.repository(**{"skills/iota-kappa/SKILL.md": "changed\n"})
        self.assertEqual(
            named_skills("Use iota-kappa for guidance.", {"iota-kappa"}),
            {"iota-kappa"},
        )
        self.assertEqual(named_skills("see iota-kappa-reviewer", {"iota-kappa"}), set())
        self.assertEqual(
            referenced_skill_problems(root),
            ["agents/guide.md: iota-kappa changed or deleted since the base ref"],
        )

    def test_a_backticked_name_is_a_reference(self):
        root = self.repository(**{"skills/theta/SKILL.md": "theta changed\n"})
        self.assertEqual(
            referenced_skill_problems(root),
            ["commands/do-three.md: theta changed or deleted since the base ref"],
        )

    def test_a_changed_skill_nobody_names_is_allowed(self):
        root = self.repository(**{"skills/gamma/SKILL.md": "gamma changed\n"})
        self.assertEqual(referenced_skill_problems(root), [])

    def test_a_rewritten_command_may_name_a_changed_skill(self):
        root = self.repository(
            **{
                "skills/alpha/SKILL.md": "alpha changed\n",
                "commands/do-one.md": "Rewritten: use skills/alpha/SKILL.md.\n",
            }
        )
        self.assertEqual(referenced_skill_problems(root), [])

    def test_a_command_naming_a_missing_skill_fails(self):
        root = self.repository(
            **{
                "commands/do-two.md": (
                    "Read skills/delta/SKILL.md and the `epsilon` skill.\n"
                )
            }
        )
        self.assertEqual(
            referenced_skill_problems(root),
            [
                "commands/do-two.md: delta does not exist",
                "commands/do-two.md: epsilon does not exist",
            ],
        )

    def test_a_command_naming_a_missing_skill_in_the_word_first_form_fails(self):
        root = self.repository(**{"commands/do-two.md": "Run skill `omega` now.\n"})
        self.assertEqual(
            referenced_skill_problems(root),
            ["commands/do-two.md: omega does not exist"],
        )

    def test_a_new_skill_named_by_a_new_command_passes(self):
        root = self.repository(
            **{
                "skills/delta/SKILL.md": "delta\n",
                "commands/do-two.md": "Read skills/delta/SKILL.md.\n",
            }
        )
        self.assertEqual(referenced_skill_problems(root), [])

    def test_a_retired_command_is_ignored(self):
        root = self.repository(
            **{"commands/do-one.md": None, "skills/alpha/SKILL.md": "alpha changed\n"}
        )
        self.assertEqual(referenced_skill_problems(root), [])


class BaseRefTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(component_state.BASE_ENV, None)

    def test_a_missing_tag_falls_back_to_the_base_commit(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        head = component_state.git(root, "rev-parse", "HEAD").strip()
        component_state.git(root, "tag", "-d", component_state.BASE_TAG)
        with mock.patch.object(component_state, "BASE_COMMIT", head):
            self.assertEqual(component_state.resolve_base(root), head)
            self.assertEqual(referenced_skill_problems(root), [])

    def test_release_base_overrides_the_tag(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        write(root, {"skills/gamma/SKILL.md": "gamma changed\n"})
        later = commit(root, "later")
        with mock.patch.dict(os.environ, {component_state.BASE_ENV: later}):
            self.assertEqual(component_state.resolve_base(root), later)

    def test_an_unresolvable_release_base_falls_back_to_the_base_commit(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        head = component_state.git(root, "rev-parse", "HEAD").strip()
        with mock.patch.dict(os.environ, {component_state.BASE_ENV: "nonexistent"}):
            with mock.patch.object(component_state, "BASE_COMMIT", head):
                self.assertEqual(component_state.resolve_base(root), head)

    def test_an_unresolvable_release_base_and_commit_fail_closed(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        with mock.patch.dict(os.environ, {component_state.BASE_ENV: "nonexistent"}):
            with mock.patch.object(component_state, "BASE_COMMIT", "0" * 40):
                with self.assertRaises(component_state.ComponentStateError) as raised:
                    referenced_skill_problems(root)
        self.assertIn("nonexistent", str(raised.exception))

    def test_no_resolvable_base_fails_closed(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        component_state.git(root, "tag", "-d", component_state.BASE_TAG)
        with mock.patch.object(component_state, "BASE_COMMIT", "0" * 40):
            with self.assertRaises(component_state.ComponentStateError) as raised:
                referenced_skill_problems(root)
        self.assertIn("Release base ref not found", str(raised.exception))

    def test_a_shallow_clone_without_the_base_fails_closed(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        base = component_state.git(root, "rev-parse", "HEAD").strip()
        component_state.git(root, "tag", "-d", component_state.BASE_TAG)
        write(root, {"skills/gamma/SKILL.md": "gamma changed\n"})
        commit(root, "later")
        clone = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, clone, True)
        component_state.git(clone, "clone", "-q", "--depth", "1", f"file://{root}", ".")
        shallow = component_state.git(clone, "rev-parse", "--is-shallow-repository")
        self.assertEqual(shallow.strip(), "true")
        with mock.patch.object(component_state, "BASE_COMMIT", base):
            with self.assertRaises(component_state.ComponentStateError) as raised:
                referenced_skill_problems(clone)
        self.assertIn(base, str(raised.exception))


class ReleasePointTests(unittest.TestCase):
    MANIFEST = {
        "additions": [
            {
                "path": "skills/delta/SKILL.md",
                "kind": "skill",
                "story": "4.9",
                "epic": 4,
            }
        ],
        "retiring": [],
    }

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(component_state.BASE_ENV, None)

    def test_a_missing_epic_four_component_fails_the_release_point(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        self.assertEqual(
            release_problems(root, 4, manifest=self.MANIFEST),
            ["missing required component: skills/delta/SKILL.md"],
        )

    def test_the_component_on_disk_passes_the_release_point(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        write(root, {"skills/delta/SKILL.md": "delta\n"})
        self.assertEqual(release_problems(root, 4, manifest=self.MANIFEST), [])
        self.assertEqual(release_problems(root, 3, manifest=self.MANIFEST), [])


class EpicEightPointTests(unittest.TestCase):
    """Story 8.53: the Epic 8 point sits between Epic 4 and Epic 5 (NFR-26)."""

    MANIFEST = {
        "additions": [
            {
                "path": "skills/delta/SKILL.md",
                "kind": "skill",
                "story": "4.9",
                "epic": 4,
            },
            {
                "path": "skills/omega/SKILL.md",
                "kind": "skill",
                "story": "8.9",
                "epic": 8,
            },
            {
                "path": "skills/later/SKILL.md",
                "kind": "skill",
                "story": "5.1",
                "epic": 5,
            },
        ],
        "retiring": [],
    }

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(component_state.BASE_ENV, None)
        self.root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        write(
            self.root,
            {"skills/delta/SKILL.md": "d\n", "skills/omega/SKILL.md": "o\n"},
        )

    def test_epic_8_is_accepted_and_a_lower_epic_tolerates_the_epic_8_skill(self):
        trimmed = {**self.MANIFEST, "additions": self.MANIFEST["additions"][:2]}
        for epic in (1, 4, 8):
            self.assertEqual(release_problems(self.root, epic, manifest=trimmed), [])

    def test_an_epic_5_skill_on_disk_fails_the_epic_8_point(self):
        write(self.root, {"skills/later/SKILL.md": "l\n"})
        self.assertEqual(
            release_problems(self.root, 8, manifest=self.MANIFEST),
            ["component of epic 5 on disk at epic 8: skills/later/SKILL.md"],
        )

    def test_the_real_plugin_carries_the_release_version_and_the_marketplace_agrees(
        self,
    ):
        # The review gate release owns the version change: the manifest and the
        # marketplace entry say 0.3.0.
        data = json.loads(
            (PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(data["version"], "0.3.0")
        market = json.loads(
            (PLUGIN.parents[1] / ".claude-plugin" / "marketplace.json").read_text(
                encoding="utf-8"
            )
        )
        entry = next(p for p in market["plugins"] if p["name"] == data["name"])
        self.assertEqual(entry["description"], data["description"])
        self.assertEqual(entry["version"], data["version"])
        keywords = {k.lower() for k in data["keywords"]}
        for word in ("kubernetes", "helm", "argo-cd", "argo-rollouts"):
            self.assertIn(word, keywords)
        self.assertTrue({"go-feature-flag", "k3d", "tilt"} <= keywords)
        self.assertFalse(
            data["description"].startswith(
                ("DevOps SDLC automation for Terraform", "Terraform")
            )
        )
        self.assertNotIn("terraform", keywords)
        self.assertFalse(data["description"].startswith("Pulumi"))
        self.assertNotRegex(
            data["description"], r"^DevOps SDLC automation for (the )?Pulumi"
        )
        # FR-72: the description and keywords name the infrastructure coverage.
        for word in (
            "k3s",
            "contabo",
            "cloudflare",
            "cloudnative-pg",
            "kafka",
            "valkey",
            "observability",
            "backup",
            "supply-chain",
            "gitops",
        ):
            self.assertIn(word, keywords)
        for phrase in (
            "Argo CD and Argo Rollouts",
            "Contabo k3s",
            "Cloudflare",
            "CloudNativePG",
            "Kafka and Valkey",
            "VictoriaMetrics and VictoriaLogs",
            "backup and recovery",
            "supply chain",
            "best-practice catalog",
        ):
            self.assertIn(phrase, data["description"])

    def test_the_ci_workflow_keeps_full_history_and_the_pinned_gates(self):
        text = (PLUGIN.parents[1] / ".github/workflows/devops-quality.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("fetch-depth: 0", text)
        for pinned in (
            "coverage@7.6.7",
            "--fail-under=100",
            "ruff@0.15.6",
            "ty@0.0.21",
            "tools/ci/bandit_scan.py plugins/devops-sdlc/scripts",
            "plugins/devops-sdlc/tests/ledger_reference",
            "plugins/devops-sdlc/tests/fixtures_runner.py",
            "Agent model check",
            "xenon@0.9.3",
            "lint_all.py",
            "unittest discover -s plugins/devops-sdlc/tests",
        ):
            self.assertIn(pinned, text)
        # Only the guard runs bandit: its pins are asserted in tools/ci/tests.
        self.assertNotRegex(text, r"\bbandit(?!\w)")

    def test_the_agent_model_check_reads_only_the_frontmatter(self):
        text = (PLUGIN.parents[1] / ".github/workflows/devops-quality.yml").read_text(
            encoding="utf-8"
        )
        step = text.split("Agent model check", 1)[1].split("- name:", 1)[0]
        self.assertIn('NR>1 && $0=="---"{exit}', step)
        self.assertNotIn("head -n 1", step)
        self.assertNotIn("print; exit", step)
        self.assertIn("while IFS= read -r m", step)

    def test_the_agent_model_check_accepts_crlf_frontmatter(self):
        import shutil
        import subprocess

        text = (PLUGIN.parents[1] / ".github/workflows/devops-quality.yml").read_text(
            encoding="utf-8"
        )
        step = text.split("Agent model check", 1)[1].split("- name:", 1)[0]
        program = re.search(r"awk '([^']+)'", step)
        self.assertIsNotNone(program)
        self.assertTrue(program.group(1).startswith('{sub(/\\r$/, "")}'))
        awk = shutil.which("awk")
        if awk is None:
            self.skipTest("awk is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            agent = pathlib.Path(tmp) / "a.md"
            agent.write_bytes(b"---\r\nname: a\r\nmodel: sonnet\r\n---\r\nbody\r\n")
            out = subprocess.run(
                [awk, program.group(1), str(agent)],
                capture_output=True,
                text=True,
                check=True,
            )
        self.assertEqual(out.stdout, "sonnet\n")

    def test_the_root_readme_row_matches_the_manifest(self):
        readme = (PLUGIN.parents[1] / "README.md").read_text(encoding="utf-8")
        self.assertIn(
            "devops-sdlc](plugins/devops-sdlc/README.md) version 0.3.0", readme
        )
        self.assertNotIn("Terraspace", readme)
        data = json.loads(
            (PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertIn(
            f"| [devops-sdlc](plugins/devops-sdlc/) | {data['description']} |",
            readme,
        )
        self.assertIn("claude plugin install devops-sdlc@vilnacrm-plugins", readme)


class EnvironmentIsolationTests(unittest.TestCase):
    def test_fixture_tests_ignore_a_release_base_absent_from_the_fixture(self):
        suite = unittest.TestSuite(
            unittest.defaultTestLoader.loadTestsFromTestCase(case)
            for case in (ReferenceRuleTests, BaseRefTests, ReleasePointTests)
        )
        with mock.patch.dict(os.environ, {component_state.BASE_ENV: "f" * 40}):
            result = unittest.TestResult()
            suite.run(result)
        self.assertEqual(result.errors + result.failures, [])
        self.assertGreater(result.testsRun, 10)


def release_epic(environ=None) -> int:
    """The epic of a release point; fails with guidance when it is not set."""
    value = (os.environ if environ is None else environ).get("RELEASE_EPIC", "")
    try:
        return int(value)
    except ValueError:
        raise AssertionError(
            f"set RELEASE_EPIC=<n> with RELEASE_POINT=1 (got {value!r})"
        ) from None


class MidCutoverTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop(component_state.BASE_ENV, None)

    def test_a_mid_cutover_tree_is_reported_by_the_rule_only(self):
        root = make_repository(BASE_FILES)
        self.addCleanup(__import__("shutil").rmtree, root, True)
        write(root, {"skills/alpha/SKILL.md": "alpha rewritten\n"})
        # RealTreeTests applies this rule to the real tree only at a release
        # point, so a mid-epic V1 stays green while the rule stays proven here.
        self.assertEqual(len(referenced_skill_problems(root)), 1)


class ReleaseEpicTests(unittest.TestCase):
    def test_a_missing_or_bad_epic_names_the_variable(self):
        for environ in ({}, {"RELEASE_EPIC": ""}, {"RELEASE_EPIC": "x"}):
            with self.assertRaises(AssertionError) as raised:
                release_epic(environ)
            self.assertIn("RELEASE_EPIC=<n>", str(raised.exception))
        self.assertEqual(release_epic({"RELEASE_EPIC": "4"}), 4)
        with mock.patch.dict(os.environ, {"RELEASE_EPIC": "5"}):
            self.assertEqual(release_epic(), 5)


class RealTreeTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("RELEASE_POINT") == "1",
        "set RELEASE_POINT=1 and RELEASE_EPIC=<n> at a release point",
    )
    def test_release_point_is_clean_on_the_real_tree(self):
        epic = release_epic()
        self.assertEqual(referenced_skill_problems(PLUGIN), [])
        self.assertEqual(release_problems(PLUGIN, epic), [])


if __name__ == "__main__":
    unittest.main()
