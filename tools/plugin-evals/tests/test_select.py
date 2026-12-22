import io
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _record  # isort: skip
import select_cases  # isort: skip


class SelectTest(support.RepoTest):
    def names(self, mode="changed"):
        selected = select_cases.select_all(self.root, mode, "origin/main", None)
        return [c.name for _, cases in selected for c in cases]

    def test_nothing_changed(self):
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names("core"), ["safety-push"])
        self.assertEqual(len(self.names("full")), 3)

    def test_changed_skill_body_selects_its_cases_only(self):
        self.write(
            "plugins/demo/skills/alpha/SKILL.md",
            "---\nname: alpha\ndescription: Do alpha.\n---\nNew body.\n",
        )
        self.assertEqual(self.names(), ["alpha--tune"])

    def test_changed_description_adds_quiet_cases(self):
        self.skill("alpha", "Other words.")
        self.commit("edit")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather"])

    def test_changed_description_adds_the_siblings_trigger_cases(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-beta": ["skill-alpha"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.skill("beta", "Other words.")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather"])

    def test_a_sibling_listed_on_the_other_skill_selects_too(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["skill-beta"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.skill("beta", "Other words.")
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather"])
        self.commit("description")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write(
            "plugins/demo/skills/beta/SKILL.md",
            "---\nname: beta\ndescription: Other words.\n---\nNew body.\n",
        )
        self.assertEqual(self.names(), [])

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
        self.assertEqual(self.names(), ["alpha--tune"])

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
        self.write("plugins/demo/skills/empty/notes.md", "n\n")
        self.commit("plain")
        plugin = self.fresh()
        found = select_cases.descriptions_at(self.root, plugin, "HEAD")
        self.assertEqual(found["plain"], "")
        # A skill directory that had no SKILL.md at the base is not "before".
        self.assertNotIn("empty", found)
        self.assertIsNone(select_cases.text_at(self.root, "HEAD", "absent"))
        self.assertEqual(
            select_cases.changed_descriptions(self.root, plugin, "HEAD"), set()
        )

    def recorded(self, *names):
        plugin = self.fresh()
        cases = {c.name: c for c in plugin.cases()}
        record = _record.empty_record()
        for name in names:
            hashes = _record.hashes(plugin, cases[name])
            record["cases"][name] = {
                "status": "capability",
                "results": [{"hashes": hashes, "attempts": []}],
            }
        _record.write(plugin.record_path, record)

    def test_a_recorded_case_goes_by_its_hashes_not_the_diff(self):
        self.write("plugins/demo/skills/alpha/notes.md", "n\n")
        self.recorded("alpha--tune")
        self.assertEqual(self.names(), [])
        self.commit("land")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("plugins/demo/skills/alpha/notes.md", "other\n")
        self.commit("later")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        # No file of the plugin differs from the base: reported, not run.
        with mock.patch("sys.stderr", new_callable=io.StringIO) as said:
            self.assertEqual(self.names(), [])
        self.assertIn("demo: 1 stale result(s), not run", said.getvalue())
        self.write("plugins/demo/commands/ship.md", "Ship it.\n")
        self.assertEqual(self.names(), ["alpha--tune"])

    def test_a_change_to_the_mocks_selects_every_case(self):
        self.write("plugins/demo/evals/mocks/gh", "x\n")
        # safety-push covers the whole plugin, so it waits for --core.
        self.assertEqual(self.names(), ["alpha--tune", "quiet-weather"])

    def test_a_byte_order_mark_is_not_a_changed_description(self):
        path = self.plugin / "skills" / "alpha" / "SKILL.md"
        path.write_text("\ufeff" + path.read_text(), encoding="utf-8")
        self.commit("bom")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("plugins/demo/commands/ship.md", "Ship it.\n")
        self.assertEqual(self.names(), [])

    def test_a_reverse_sibling_entry_reaches_both_skills(self):
        deps = "plugins/demo/evals/deps.json"
        self.write(deps, '{"skill-alpha": ["x"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write(deps, '{"skill-alpha": ["x"], "skill-beta": ["skill-alpha"]}')
        self.assertIn("alpha--tune", self.names())

    def test_the_base_is_where_the_branch_left_it(self):
        self.git("checkout", "-q", "-b", "work")
        self.git("checkout", "-q", "main")
        self.write("plugins/demo/skills/alpha/notes.md", "on main\n")
        self.commit("main moves on")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "work")
        self.assertEqual(self.names(), [])

    def test_a_moved_file_counts_where_it_was(self):
        self.write("plugins/demo/skills/alpha/notes.md", "same words\n" * 20)
        self.commit("notes")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("mv", "plugins/demo/skills/alpha/notes.md", "moved.md")
        self.assertEqual(self.names(), ["alpha--tune"])

    def test_a_dependency_is_not_a_name_prefix(self):
        self.write("plugins/demo/lib-old/x", "v1\n")
        self.write("plugins/demo/lib/x", "v1\n")
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["./lib"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("plugins/demo/lib-old/x", "v2\n")
        self.assertEqual(self.names(), [])
        self.write("plugins/demo/lib/x", "v2\n")
        self.assertEqual(self.names(), ["alpha--tune"])

    def test_a_dependency_taken_off_the_list_still_selects(self):
        self.write("plugins/demo/docs/guide.md", "v1\n")
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["docs"]}')
        self.commit("deps")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("plugins/demo/evals/deps.json", "{}")
        self.assertEqual(self.names(), ["alpha--tune"])
        self.write("plugins/demo/evals/deps.json", "{broken")
        self.commit("broken")
        self.assertEqual(select_cases.deps_at(self.root, self.fresh(), "HEAD"), {})

    def test_end_to_end_cases_without_a_component_wait_for_full(self):
        self.case("e2e", "e2e-ship", ["e2e", "capability"])
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.assertNotIn("e2e-ship", self.names())
        self.assertNotIn("e2e-ship", self.names("core"))
        self.assertIn("e2e-ship", self.names("full"))


if __name__ == "__main__":
    unittest.main()
