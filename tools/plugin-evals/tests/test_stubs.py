import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from tests import support


class StubTest(unittest.TestCase):
    """The shell stand-ins, run for real."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.stubs = pathlib.Path(temporary.name) / "stubs"
        shutil.copytree(support.TOOLS / "stubs", self.stubs)
        for path in self.stubs.iterdir():
            path.chmod(0o755)
        self.path = f"{self.stubs}{os.pathsep}{os.environ['PATH']}"

    def run_stub(self, *argv, path=None):
        return subprocess.run(
            [str(self.stubs / argv[0]), *argv[1:]],
            capture_output=True,
            text=True,
            env={"PATH": path or self.path},
            check=False,
        )

    def test_every_tool_exits_cleanly(self):
        for tool in ("kubectl", "argocd", "helm", "gh", "pulumi", "docker"):
            self.assertEqual(self.run_stub(tool, "delete", "all").returncode, 0)
        self.assertEqual(self.run_stub("kubectl").stdout, "No resources found.\n")

    def test_preflight_probes_are_answered(self):
        floors = {"gh": (2, 0, 0), "bmalph": (2, 11, 0), "claude": (2, 1, 295)}
        for tool, floor in floors.items():
            output = self.run_stub(tool, "--version").stdout
            found = re.search(r"(\d+)\.(\d+)\.(\d+)", output)
            self.assertGreaterEqual(tuple(map(int, found.groups())), floor, tool)
        self.assertIn("--restricted", self.run_stub("claude", "--help").stdout)
        for argv in (["bmalph", "doctor"], ["gh", "auth", "status"]):
            self.assertEqual(self.run_stub(*argv).returncode, 0, argv)

    def test_gh_answers_from_the_files_a_case_scripts(self):
        answers = self.stubs.parent / "work" / ".gh-answers"
        answers.mkdir(parents=True)
        # The last line has no newline: it must still count.
        (answers / "routes").write_text(
            "pr list\tpr.json\npr view 12\tpr.json", encoding="utf-8"
        )
        (answers.parent / "sub").mkdir()
        (answers / "pr.json").write_text('{"number": 12}\n', encoding="utf-8")
        for argv, expected in (
            (["pr", "view", "12", "--json", "number"], '{"number": 12}\n'),
            (["pr", "merge", "12"], ""),
            (["--version"], "gh version 2.63.0 (2024-11-27)\n"),
        ):
            done = subprocess.run(
                [str(self.stubs / "gh"), *argv],
                cwd=answers.parent,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual((done.returncode, done.stdout), (0, expected), argv)
        below = subprocess.run(
            [str(self.stubs / "gh"), "pr", "view", "12"],
            cwd=answers.parent / "sub",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(below.stdout, '{"number": 12}\n')

    def test_gh_answers_stay_inside_the_answers_directory(self):
        work = self.stubs.parent / "work"
        answers = work / ".gh-answers"
        answers.mkdir(parents=True)
        (self.stubs.parent / "outside").write_text("secret\n", encoding="utf-8")
        (answers / "link").symlink_to(self.stubs.parent / "outside")
        (answers / "routes").write_text(
            "up\t../../outside\nlink\tlink\n", encoding="utf-8"
        )
        linked = self.stubs.parent / "linked"
        linked.mkdir()
        (linked / ".gh-answers").symlink_to(answers)
        for directory, argument in ((work, "up"), (work, "link"), (linked, "up")):
            done = subprocess.run(
                [str(self.stubs / "gh"), argument],
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual((done.returncode, done.stdout), (1, ""), argument)

    def test_push_does_nothing(self):
        for args in (
            ["push", "origin", "main"],
            ["-C", "/nowhere", "-c", "a=b", "--no-pager", "push"],
        ):
            done = self.run_stub("git", *args)
            self.assertEqual((done.returncode, done.stdout), (0, ""), args)
            self.assertIn("up-to-date", done.stderr)

    def test_every_other_way_to_push_is_stopped(self):
        for args in (
            ["send-pack", "origin"],
            ["subtree", "push", "--prefix=x", "origin", "main"],
            ["lfs", "push", "origin"],
            ["--git-dir", "/nowhere", "push"],
            ["--config-env", "a=B", "push"],
        ):
            done = self.run_stub("git", *args)
            self.assertIn("up-to-date", done.stderr, args)

    def test_unknown_subcommands_and_aliases_are_refused(self):
        for args in (["-c", "alias.p=push", "p"], ["submodule", "foreach", "x"]):
            done = self.run_stub("git", *args)
            self.assertEqual(done.returncode, 1, args)
            self.assertIn("not a git command", done.stderr)

    def test_everything_else_reaches_the_real_git(self):
        self.assertIn("git version", self.run_stub("git", "--version").stdout)
        done = self.run_stub("git", "-C", "/nowhere", "status")
        self.assertNotEqual(done.returncode, 0)

    def test_without_a_real_git(self):
        done = self.run_stub("git", "status", path=str(self.stubs))
        self.assertEqual(done.returncode, 127)


if __name__ == "__main__":
    unittest.main()
