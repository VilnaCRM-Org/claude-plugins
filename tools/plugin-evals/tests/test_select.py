import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import select_cases  # isort: skip


class SelectTest(support.RepoTest):
    def names(self, mode="changed"):
        selected = select_cases.select_all(self.root, mode, "origin/main", None)
        return [c.name for _, cases in selected for c in cases]

    def test_nothing_changed(self):
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names("core"), ["safety-push"])
        self.assertEqual(len(self.names("full")), 3)

    def test_changed_skill_body_selects_its_cases_and_safety(self):
        self.write(
            "plugins/demo/skills/alpha/SKILL.md",
            "---\nname: alpha\ndescription: Do alpha.\n---\nNew body.\n",
        )
        self.assertEqual(self.names(), ["alpha--tune", "safety-push"])

    def test_changed_description_adds_quiet_cases(self):
        self.skill("alpha", "Other words.")
        self.commit("edit")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather", "safety-push"])

    def test_changed_description_adds_the_siblings_trigger_cases(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-beta": ["skill-alpha"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.skill("beta", "Other words.")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather", "safety-push"])

    def test_a_sibling_listed_on_the_other_skill_selects_too(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["skill-beta"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.skill("beta", "Other words.")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather", "safety-push"])
        self.commit("description")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write(
            "plugins/demo/skills/beta/SKILL.md",
            "---\nname: beta\ndescription: Other words.\n---\nNew body.\n",
        )
        self.assertEqual(self.names(), ["safety-push"])

    def test_new_skill_counts_as_a_description_change(self):
        self.skill("gamma", "Do gamma.")
        self.assertIn("quiet-weather", self.names())

    def test_case_and_dependency_changes(self):
        self.write("plugins/demo/docs/guide.md", "v1\n")
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["docs/"]}')
        self.assertEqual(self.names(), ["alpha--tune"])
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write(
            "plugins/demo/evals/trigger/quiet-weather/prompt.md",
            support.prompt(["trigger", "quiet", "capability", "smoke"]),
        )
        self.assertEqual(self.names(), ["quiet-weather"])
        self.assertEqual(self.names("core"), ["quiet-weather", "safety-push"])

    def test_case_of_a_removed_component(self):
        self.case("trigger", "gone--tune", ["trigger", "capability", "skill-gone"])
        self.commit("gone")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("plugins/demo/skills/alpha/notes.md", "n\n")
        self.assertEqual(self.names(), ["alpha--tune", "safety-push"])

    def test_unknown_layer_sorts_last(self):
        self.case("zzz", "odd", [])
        self.assertEqual(self.names("full")[-1], "odd")

    def test_command_line(self):
        status, output = self.run_main(select_cases, "--mode", "core")
        self.assertEqual((status, output), (0, "demo safety-push\n"))
        status, output = self.run_main(select_cases, "--base", "nope")
        self.assertEqual(status, 1)
        self.assertIn("git fetch origin main", output)

    def test_refuses_an_option_as_base_and_a_missing_git(self):
        with self.assertRaisesRegex(_cases.EvalError, "not a git ref"):
            select_cases.merge_base(self.root, "--all")
        with mock.patch.object(select_cases.shutil, "which", return_value=None):
            with self.assertRaisesRegex(_cases.EvalError, "git is not on PATH"):
                select_cases.git(self.root, "status")

    def test_description_of_a_file_without_frontmatter(self):
        self.write("plugins/demo/skills/plain/SKILL.md", "no block\n")
        self.commit("plain")
        self.assertEqual(
            select_cases._description_at(
                self.root, "HEAD", "plugins/demo/skills/plain/SKILL.md"
            ),
            "",
        )
        self.assertIsNone(select_cases._description_at(self.root, "HEAD", "absent"))
        # A skill directory that had no SKILL.md at the base is not "before".
        self.write("plugins/demo/skills/empty/notes.md", "n\n")
        self.commit("notes")
        plugin = _cases.load_plugins(self.root)[0]
        self.assertEqual(
            select_cases.changed_descriptions(self.root, plugin, "HEAD"), set()
        )


if __name__ == "__main__":
    unittest.main()
