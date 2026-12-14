"""Tests for the GitHub marker-comment adapter (Story 1.8)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import gh_comments as gh  # noqa: E402

BIN = PLUGIN / "tests" / "fixtures" / "bin"
MARKER = "<!-- sdlc-result -->"
REPO = "org/repo"


def raw(comment_id: int, body: str, stamp: str, login: str = "bot") -> dict:
    return {
        "id": comment_id,
        "body": body,
        "updated_at": stamp,
        "user": {"login": login},
    }


class RacingGh:
    """An in-memory gh in which a rival comment appears while this writer posts."""

    def __init__(self, rival_first: bool) -> None:
        self.comments: list[dict] = []
        self.rival_first = rival_first
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append(args)
        if args[1] == "user":
            return "bot\n"
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        route = args[-3] if "--input" in args else args[-1]
        if method == "GET":
            return json.dumps([self.comments])
        if method == "POST":
            mine = raw(2 if self.rival_first else 1, json.loads(stdin)["body"], "t1")
            rival = raw(1 if self.rival_first else 2, f"{MARKER}\nrival", "t0")
            self.comments.extend([rival, mine])
            self.comments.sort(key=lambda c: c["id"])
            return json.dumps(mine)
        comment_id = int(route.rsplit("/", 1)[1])
        if method == "DELETE":
            self.comments = [c for c in self.comments if c["id"] != comment_id]
            return ""
        target = next(c for c in self.comments if c["id"] == comment_id)
        target["body"] = json.loads(stdin)["body"]
        return json.dumps(target)


class ConcurrentCreateTests(unittest.TestCase):
    def upsert(self, runner: RacingGh):
        return gh.upsert(
            REPO, 7, MARKER, "bot", f"{MARKER}\nmine", allow_network=True, runner=runner
        )

    def test_a_younger_duplicate_is_removed_and_the_oldest_gets_the_body(self) -> None:
        runner = RacingGh(rival_first=True)
        stored = self.upsert(runner)
        self.assertEqual([c["id"] for c in runner.comments], [1])
        self.assertEqual(runner.comments[0]["body"], f"{MARKER}\nmine")
        self.assertEqual((stored["id"], stored["created"]), (1, False))
        self.assertIn(
            ["api", "-X", "DELETE", f"repos/{REPO}/issues/comments/2"], runner.calls
        )

    def test_the_oldest_duplicate_is_kept_by_its_own_writer(self) -> None:
        runner = RacingGh(rival_first=False)
        stored = self.upsert(runner)
        self.assertEqual([c["id"] for c in runner.comments], [1, 2])
        self.assertEqual((stored["id"], stored["created"]), (1, True))
        self.assertFalse(any("DELETE" in call for call in runner.calls))

    def test_a_listing_that_does_not_show_the_new_comment_keeps_it(self) -> None:
        runner = RacingGh(rival_first=False)
        original = runner.__call__

        def blind(args, stdin=None):
            out = original(args, stdin)
            if args[-1].endswith("/comments") and "-X" not in args:
                return json.dumps([[]])
            return out

        stored = self.upsert(blind)  # type: ignore[arg-type]
        self.assertTrue(stored["created"])


class FakeGhCase(unittest.TestCase):
    """Runs the real default runner against the fake gh executable."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name) / "state.json"
        self.set_state([])
        env = {
            "PATH": f"{BIN}{os.pathsep}{os.environ['PATH']}",
            "GH_FAKE_STATE": str(self.state),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_state(self, comments: list[dict]) -> None:
        data = {"login": "bot", "clock": 0, "comments": comments}
        self.state.write_text(json.dumps(data), encoding="utf-8")

    def comments(self) -> list[dict]:
        return json.loads(self.state.read_text(encoding="utf-8"))["comments"]

    def upsert(self, body: str, **kwargs):
        kwargs.setdefault("allow_network", True)
        return gh.upsert(REPO, 7, MARKER, "bot", body, **kwargs)

    def test_two_upserts_leave_one_comment(self) -> None:
        first = self.upsert(f"{MARKER}\none")
        second = self.upsert(f"{MARKER}\ntwo")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(len(self.comments()), 1)
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\ntwo")

    def test_an_unchanged_body_is_returned_without_a_write(self) -> None:
        first = self.upsert(f"{MARKER}\none")
        calls: list[list[str]] = []

        def spy(args, stdin=None):
            calls.append(args)
            return gh.default_runner(args, stdin)

        again = self.upsert(f"{MARKER}\none", runner=spy)
        self.assertFalse(again["created"])
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["updated_at"], first["updated_at"])
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\none")
        self.assertFalse([c for c in calls if "-X" in c])

    def test_a_changed_body_is_patched(self) -> None:
        self.upsert(f"{MARKER}\none")
        calls: list[list[str]] = []

        def spy(args, stdin=None):
            calls.append(args)
            return gh.default_runner(args, stdin)

        again = self.upsert(f"{MARKER}\ntwo", runner=spy)
        self.assertFalse(again["created"])
        self.assertEqual([c[c.index("-X") + 1] for c in calls if "-X" in c], ["PATCH"])
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\ntwo")

    def test_marker_is_prepended_when_missing(self) -> None:
        self.upsert("plain")
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\nplain")

    def test_expected_updated_at_match_edits(self) -> None:
        first = self.upsert(f"{MARKER}\none")
        second = self.upsert(f"{MARKER}\ntwo", expected_updated_at=first["updated_at"])
        self.assertEqual(second["id"], first["id"])

    def test_foreign_edit_conflicts_and_writes_nothing(self) -> None:
        first = self.upsert(f"{MARKER}\none")
        comments = self.comments()
        comments[0]["body"] = f"{MARKER}\nforeign"
        comments[0]["updated_at"] = "2026-12-13T09:00:00Z"
        self.set_state(comments)
        with self.assertRaises(gh.ConflictError):
            self.upsert(f"{MARKER}\nmine", expected_updated_at=first["updated_at"])
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\nforeign")

    def test_expected_but_missing_conflicts(self) -> None:
        with self.assertRaises(gh.ConflictError):
            self.upsert(MARKER, expected_updated_at="2026-12-13T00:00:01Z")
        self.assertEqual(self.comments(), [])

    def test_secret_is_redacted_before_posting(self) -> None:
        self.upsert(f"{MARKER}\ntoken=supersecretvalue123")
        self.assertNotIn("supersecretvalue123", self.comments()[0]["body"])

    def test_posting_without_network_flag_is_refused(self) -> None:
        with self.assertRaises(gh.NetworkRefusedError):
            self.upsert(MARKER, allow_network=False)
        self.assertEqual(self.comments(), [])

    def test_find_skips_other_authors_and_markers(self) -> None:
        self.set_state(
            [
                raw(1, f"{MARKER} x", "t1", "someone"),
                raw(2, "no marker", "t2"),
                raw(3, f"{MARKER} mine", "t3"),
            ]
        )
        found = gh.find(REPO, 7, MARKER, "bot")
        self.assertEqual(found["id"], 3)
        self.assertIsNone(gh.find(REPO, 7, "<!-- other -->", "bot"))

    def test_comment_without_user_has_no_author(self) -> None:
        self.set_state([{"id": 1, "body": MARKER, "updated_at": "t", "user": None}])
        self.assertIsNone(gh.find(REPO, 7, MARKER, "bot"))

    def test_current_login(self) -> None:
        self.assertEqual(gh.current_login(), "bot")

    def test_gh_failure_is_raised_and_redacted(self) -> None:
        with mock.patch.dict(os.environ, {"GH_FAKE_FAIL": "1"}):
            with self.assertRaises(gh.GhError) as caught:
                gh.find(REPO, 7, MARKER, "bot")
        self.assertIn("exited 4", str(caught.exception))
        self.assertNotIn("abc123abc123abc123", str(caught.exception))

    def test_malformed_json_is_raised(self) -> None:
        with mock.patch.dict(os.environ, {"GH_FAKE_GARBAGE": "1"}):
            with self.assertRaises(gh.GhError):
                gh.find(REPO, 7, MARKER, "bot")


class RunnerTest(unittest.TestCase):
    def test_missing_gh_binary(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
            with self.assertRaises(gh.GhError):
                gh.default_runner(["api", "user"])

    def test_timeout(self) -> None:
        error = subprocess.TimeoutExpired("gh", 1)
        with mock.patch("subprocess.run", side_effect=error):
            with self.assertRaises(gh.GhError):
                gh.default_runner(["api", "user"])


class InjectedRunnerTest(unittest.TestCase):
    def runner(self, output: str):
        return lambda args, stdin: output

    def test_empty_login(self) -> None:
        with self.assertRaises(gh.GhError):
            gh.current_login(self.runner("\n"))

    def test_unexpected_shapes(self) -> None:
        for output in ('{"a": 1}', "[1]", "[[1]]", '[[{"id": 1}]]'):
            with self.subTest(output=output):
                with self.assertRaises(gh.GhError):
                    gh.list_comments(REPO, 7, self.runner(output))

    def test_repo_must_be_owner_slash_name(self) -> None:
        for repo in ("o/r/../../x", "o", "o/r/x", "../r", "o/..", "o/r?x", ""):
            with self.subTest(repo=repo):
                with self.assertRaises(gh.GhError):
                    gh.list_comments(repo, 7, self.runner("[[]]"))
                with self.assertRaises(gh.GhError):
                    gh.upsert(repo, 7, MARKER, "bot", "x", allow_network=True)

    def test_created_comment_response_must_be_valid(self) -> None:
        def runner(args: list[str], stdin: str | None) -> str:
            return "[[]]" if "--slurp" in args else "{}"

        with self.assertRaises(gh.GhError):
            gh.upsert(REPO, 7, MARKER, "bot", "x", allow_network=True, runner=runner)


if __name__ == "__main__":
    unittest.main()
