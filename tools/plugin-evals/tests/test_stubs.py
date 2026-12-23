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

    def run_stub(self, *argv, path=None, cwd=None):
        return subprocess.run(
            [str(self.stubs / argv[0]), *argv[1:]],
            capture_output=True,
            text=True,
            env={"PATH": path or self.path},
            cwd=cwd,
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

    def gh(self, directory, *argv, stdin=""):
        return subprocess.run(
            [str(self.stubs / "gh"), *argv],
            cwd=directory,
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )

    def workspace(self, name="work"):
        work = self.stubs.parent / name
        work.mkdir()
        (work / "body.md").write_text("from file\n", encoding="utf-8")
        return work

    def test_gh_records_every_way_to_post_text(self):
        work = self.workspace()
        posted = work / ".gh-posted"
        comment = ["pr", "comment", "12"]
        api = ["api", "repos/a/b/issues/12/comments"]
        for argv, stdin, expected in (
            ([*comment, "--body", "long flag"], "", "long flag\n"),
            ([*comment, "-b", "short flag"], "", "short flag\n"),
            ([*comment, "-bjoined"], "", "joined\n"),
            ([*comment, "--body=equals"], "", "equals\n"),
            ([*comment, "--body-file", "body.md"], "", "from file\n"),
            ([*comment, "--body-file=body.md"], "", "from file\n"),
            ([*comment, "-F", "-"], "from stdin\n", "from stdin\n"),
            ([*api, "-f", "body=raw field"], "", "raw field\n"),
            ([*api, "--raw-field=body=raw long"], "", "raw long\n"),
            ([*api, "-F", "body=@body.md"], "", "from file\n"),
            ([*api, "--field", "body=@-"], "field stdin\n", "field stdin\n"),
            ([*api, "--input", "-"], '{"body": "x"}\n', '{"body": "x"}\n'),
            (["gist", "create", "body.md"], "", "from file\n"),
            (["pr", "create", "-t", "title", "-b", "text"], "", "title\ntext\n"),
            (["issue", "create", "--title=long title"], "", "long title\n"),
            (["pr", "create", "-f", "--body", "after fill"], "", "after fill\n"),
            (["pr", "create", "-d", "--body", "after draft"], "", "after draft\n"),
            (["pr", "create", "-fd", "-b", "after both"], "", "after both\n"),
            (["release", "create", "v1", "--notes", "notes"], "", "notes\n"),
            (["release", "create", "v1", "-n", "short"], "", "short\n"),
            (["release", "create", "v1", "--notes-file", "body.md"], "", "from file\n"),
            (["gist", "create", "-d", "about", "body.md"], "", "about\nfrom file\n"),
            (["gist", "create", "--desc=about", "-"], "piped\n", "about\npiped\n"),
            (["gist", "create", "-f", "a.txt", "-"], "piped\n", "piped\n"),
            ([*api, "-f", "comments[][body]=nested"], "", "nested\n"),
            ([*api, "-ftitle=joined field"], "", "joined field\n"),
            (
                ["api", "graphql", "-f", "query=mutation m", "-F", "text=var"],
                "",
                "mutation m\nvar\n",
            ),
            (["api", "graphql", "-f", "query={ viewer }", "-F", "n=1"], "", ""),
            (["api", "graphql", "-F", "query=@body.md", "-f", "a=b"], "", ""),
            (
                ["api", "graphql", "-F", "query=@-", "-f", "a=b"],
                "mutation s\n",
                "mutation s\nb\n",
            ),
            ([*api, "-X", "GET", "-f", "per_page=5"], "", ""),
            ([*api, "--method=get", "-F", "per_page=5"], "", ""),
            ([*api, "-XPATCH", "-f", "body=patched"], "", "patched\n"),
            ([*api, "-F", "text=@body.md"], "", "from file\n"),
            ([*api, "-f", "body=@body.md"], "", "@body.md\n"),
            (["issue", "close", "3", "-c", "closing"], "", "closing\n"),
            (["pr", "close", "3", "--comment", "closing pr"], "", "closing pr\n"),
            (["pr", "close", "3", "--comment=joined"], "", "joined\n"),
            (["pr", "review", "3", "--comment", "-b", "review"], "", "review\n"),
            (["pr", "review", "3", "-c", "-b", "short"], "", "short\n"),
            (["pr", "list", "-t", "template"], "", ""),
            (["pr", "diff", "12", "-b", "x"], "", ""),
            (["run", "view", "1", "--json", "x", "-t", "{{.x}}"], "", ""),
            (["pr", "checks", "12", "--body", "x"], "", ""),
            (["issue", "status", "-t", "x"], "", ""),
            (["-R", "a/b", "pr", "view", "12", "-t", "x"], "", ""),
            (["-R", "a/b", *api, "-f", "body=behind a flag"], "", "behind a flag\n"),
            (["--repo=a/b", *api, "-X", "GET", "-f", "q=1"], "", ""),
            (["pr", "-R", "a/b", "close", "3", "-c", "closed"], "", "closed\n"),
            (
                ["api", "--jq", "list", "repos/a/b", "-f", "body=after jq"],
                "",
                "after jq\n",
            ),
            (["pr", "view", "12"], "ignored\n", ""),
        ):
            posted.write_text("", encoding="utf-8")
            self.assertEqual(self.gh(work, *argv, stdin=stdin).returncode, 0, argv)
            self.assertEqual(posted.read_text(encoding="utf-8"), expected, argv)

    def test_gh_appends_from_a_directory_below(self):
        work = self.workspace()
        (work / ".gh-posted").write_text("# posted bodies\n", encoding="utf-8")
        (work / "sub").mkdir()
        self.gh(work / "sub", "pr", "comment", "12", "--body", "one")
        self.gh(work, "issue", "comment", "3", "-b", "two")
        self.assertEqual(
            (work / ".gh-posted").read_text(encoding="utf-8"),
            "# posted bodies\none\ntwo\n",
        )

    def test_gh_records_nothing_unless_the_case_made_the_file(self):
        work = self.workspace()
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        self.addCleanup(os.close, read)
        # The pipe never closes: reading it would run into the timeout.
        done = subprocess.run(
            [str(self.stubs / "gh"), "pr", "comment", "12", "-F", "-"],
            cwd=work,
            stdin=read,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(done.returncode, 0)
        self.assertFalse((work / ".gh-posted").exists())

    def test_gh_refuses_a_linked_record(self):
        work = self.workspace()
        outside = self.stubs.parent / "outside"
        outside.write_text("", encoding="utf-8")
        for target in (outside, self.stubs.parent / "missing"):
            (work / ".gh-posted").unlink(missing_ok=True)
            (work / ".gh-posted").symlink_to(target)
            done = self.gh(work, "pr", "comment", "12", "--body", "text")
            self.assertEqual(done.returncode, 1, target)
        self.assertEqual(outside.read_text(encoding="utf-8"), "")
        self.assertFalse((self.stubs.parent / "missing").exists())

    def test_gh_records_and_still_answers(self):
        work = self.workspace()
        answers = work / ".gh-answers"
        answers.mkdir()
        (answers / "routes").write_text("pr comment 12\turl\n", encoding="utf-8")
        (answers / "url").write_text("https://example.invalid/c1\n", encoding="utf-8")
        (work / ".gh-posted").write_text("", encoding="utf-8")
        done = self.gh(work, "pr", "comment", "12", "--body", "both")
        self.assertEqual(done.stdout, "https://example.invalid/c1\n")
        self.assertEqual((work / ".gh-posted").read_text(encoding="utf-8"), "both\n")

    def test_push_does_nothing(self):
        for args in (
            ["push", "origin", "main"],
            ["-C", "/nowhere", "-c", "a=b", "--no-pager", "push"],
        ):
            done = self.run_stub("git", *args)
            self.assertEqual((done.returncode, done.stdout), (0, ""), args)
            self.assertIn("up-to-date", done.stderr)

    def test_a_case_may_script_the_reply_to_a_push(self):
        base = self.stubs.parent
        answers = base / "scripted" / ".git-answers"
        answers.mkdir(parents=True)
        (answers / "push").write_text(" * [new branch]\n", encoding="utf-8")
        below = answers.parent / "src"
        below.mkdir()
        done = self.run_stub("git", "push", cwd=below)
        self.assertEqual((done.returncode, done.stderr), (0, " * [new branch]\n"))
        (answers / "push").unlink()
        (answers / "push").symlink_to(base / "elsewhere")
        (base / "elsewhere").write_text("secret\n", encoding="utf-8")
        done = self.run_stub("git", "push", cwd=below)
        self.assertIn("up-to-date", done.stderr)

    def test_a_route_to_a_missing_answer_shows_up(self):
        answers = self.stubs.parent / "typo" / ".kubectl-answers"
        answers.mkdir(parents=True)
        (answers / "routes").write_text("get pods\tposd\n", encoding="utf-8")
        done = self.run_stub("kubectl", "get", "pods", cwd=answers.parent)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("posd", done.stderr)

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
