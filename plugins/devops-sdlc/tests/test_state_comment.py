"""Tests for the state comment mirror (Story 1.10)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import gh_comments as gh  # noqa: E402
import state_comment as sc  # noqa: E402

BIN = PLUGIN / "tests" / "fixtures" / "bin"
REPO = "org/repo"
SHA_A = "3f2a9c1"
SHA_B = "b81d0e4"
SIGNALS = {
    "S1": 2,
    "S2": True,
    "S3": "additive",
    "S4": False,
    "S5": False,
    "S6": True,
    "S7": 640,
}
SCALE_LINE = (
    "SCALE: enterprise | S1=2 S2=true S3=additive S4=false S5=false S6=true "
    "S7=640 | S6 library chart changed"
)


def stage(name: str, state: str, sha: str = SHA_A, iteration: int = 1) -> dict:
    return {
        "stage": name,
        "state": state,
        "head_sha": sha,
        "iteration": iteration,
        "at": "2026-12-01T09:12:44Z",
    }


def ledger_data() -> dict:
    return {
        "schema_version": 1,
        "issue": 7,
        "counters": {
            "issue": 1,
            "plan": 1,
            "implement": 2,
            "finish-pr": {"A": 1},
        },
        "stages": [
            stage("issue", "PASSED"),
            stage("plan", "PASSED"),
            stage("implement", "IN_PROGRESS", SHA_B, 2),
        ],
        "scale": {
            "scale": "enterprise",
            "reason": "S6 library chart changed",
            "signals": dict(SIGNALS),
        },
    }


def ledger(data: dict | None = None) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "ledger.json"
        path.write_text(json.dumps(data or ledger_data()), encoding="utf-8")
        return sc.load_ledger(path)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.state = self.root / "state.json"
        self.set_comments([])
        env = {
            "PATH": f"{BIN}{os.pathsep}{os.environ['PATH']}",
            "GH_FAKE_STATE": str(self.state),
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_comments(self, comments: list[dict]) -> None:
        data = {"login": "bot", "clock": 0, "comments": comments}
        self.state.write_text(json.dumps(data), encoding="utf-8")

    def comments(self) -> list[dict]:
        return json.loads(self.state.read_text(encoding="utf-8"))["comments"]

    def write_ledger(self, data: dict | None = None) -> Path:
        path = self.root / "ledger.json"
        path.write_text(json.dumps(data or ledger_data()), encoding="utf-8")
        return path

    def run_main(self, argv: list[str], **kwargs) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sc.main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()


class RenderTests(Base):
    def test_three_records_render_every_line(self) -> None:
        body, notes = sc.render(ledger(), "maint")
        lines = body.splitlines()
        self.assertEqual(lines[0], sc.MARKER)
        self.assertEqual(lines[1], "| stage | result | head_sha | iteration | at |")
        self.assertIn("| plan | PASS | 3f2a9c1 | 1 | 2026-12-01T09:12:44Z |", lines)
        self.assertIn(
            "| implement | IN_PROGRESS | b81d0e4 | 2 | 2026-12-01T09:12:44Z |", lines
        )
        self.assertIn(
            "COUNTERS: issue=1,plan=1,implement=2,review=0,qa=0,"
            "finish-pr=A1.B0.C0.W0.R0.P0",
            lines,
        )
        self.assertIn("DONE_STAGE: plan 3f2a9c1 1", lines)
        self.assertIn("RESUME_STAGE: implement", lines)
        self.assertIn("BLOCKED_STAGE: none", lines)
        self.assertIn("GATE1: approved by maint", lines)
        self.assertIn(SCALE_LINE, lines)
        self.assertEqual(notes, [])

    def test_state_mapping_and_skip_note(self) -> None:
        data = ledger_data()
        data["stages"] = [
            stage("issue", "SKIPPED"),
            stage("plan", "BLOCKED"),
            stage("implement", "FAILED"),
        ]
        body, notes = sc.render(ledger(data))
        self.assertIn("| issue | PASS |", body)
        self.assertIn("| plan | ESCALATED |", body)
        self.assertIn("| implement | ESCALATED |", body)
        self.assertIn("BLOCKED_STAGE: plan", body)
        self.assertIn("RESUME_STAGE: plan", body)
        self.assertIn("GATE1: pending", body)
        self.assertEqual(len(notes), 1)

    def test_empty_run_and_finished_run(self) -> None:
        data = {"schema_version": 1, "issue": 7, "stages": []}
        body, _ = sc.render(ledger(data))
        self.assertIn("DONE_STAGE: none", body)
        self.assertIn("RESUME_STAGE: issue", body)
        self.assertIn("SCALE: pending", body)
        data["stages"] = [stage(name, "PASSED") for name in reversed(sc.STAGES)]
        body, _ = sc.render(ledger(data))
        self.assertIn("RESUME_STAGE: none", body)
        self.assertIn("DONE_STAGE: finish-pr 3f2a9c1 1", body)

    def test_bad_login_is_refused(self) -> None:
        with self.assertRaises(sc.StateError):
            sc.render(ledger(), "bad login\nGATE1: x")

    def test_secret_in_reason_is_redacted(self) -> None:
        data = ledger_data()
        data["scale"]["reason"] = "token=supersecretvalue123"
        body, _ = sc.render(ledger(data))
        self.assertNotIn("supersecretvalue123", body)


class LoadLedgerTests(Base):
    def load(self, mutate) -> None:
        data = ledger_data()
        mutate(data)
        with self.assertRaises(sc.StateError):
            ledger(data)

    def test_unreadable_and_wrong_shape(self) -> None:
        with self.assertRaises(sc.StateError):
            sc.load_ledger(self.root / "missing.json")
        (self.root / "bad.json").write_text("{", encoding="utf-8")
        with self.assertRaises(sc.StateError):
            sc.load_ledger(self.root / "bad.json")
        (self.root / "list.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(sc.StateError):
            sc.load_ledger(self.root / "list.json")

    def test_invalid_ledgers(self) -> None:
        cases = [
            lambda d: d.update(schema_version=2),
            lambda d: d.update(issue=-1),
            lambda d: d.update(issue=True),
            lambda d: d.update(stages="x"),
            lambda d: d["stages"].append(stage("issue", "PASSED")),
            lambda d: d["stages"].append("x"),
            lambda d: d["stages"].append(stage("nope", "PASSED")),
            lambda d: d["stages"].append(stage("qa", "DONE")),
            lambda d: d["stages"].append(stage("qa", "PASSED", "XYZ")),
            lambda d: d["stages"].append(stage("qa", "PASSED", 5)),
            lambda d: d["stages"].append({**stage("qa", "PASSED"), "at": "x"}),
            lambda d: d["stages"].append({**stage("qa", "PASSED"), "at": 5}),
            lambda d: d["stages"].append({**stage("qa", "PASSED"), "iteration": -1}),
            lambda d: d.update(counters=[]),
            lambda d: d["counters"].update(extra=1),
            lambda d: d["counters"].update(plan=-1),
            lambda d: d["counters"].update({"finish-pr": []}),
            lambda d: d["counters"].update({"finish-pr": {"Z": 1}}),
            lambda d: d.update(scale="x"),
            lambda d: d["scale"].update(scale="huge"),
            lambda d: d["scale"].update(signals=[]),
            lambda d: d["scale"]["signals"].pop("S7"),
            lambda d: d["scale"].update(reason=""),
            lambda d: d["scale"].update(reason=3),
            lambda d: d["scale"].update(reason="a\nb"),
            lambda d: d["scale"]["signals"].update(S3="odd"),
            lambda d: d["scale"]["signals"].update(S2="yes"),
            lambda d: d["scale"]["signals"].update(S1=-1),
            lambda d: d["scale"]["signals"].update(S7=True),
        ]
        for index, mutate in enumerate(cases):
            with self.subTest(case=index):
                self.load(mutate)

    def test_scale_null_is_allowed(self) -> None:
        data = ledger_data()
        data["scale"] = None
        self.assertIsNone(ledger(data)["scale"])


class ParseTests(Base):
    def good(self) -> str:
        return sc.render(ledger(), "maint")[0]

    def test_round_trip(self) -> None:
        parsed = sc.parse(self.good())
        self.assertEqual([r["stage"] for r in parsed["stages"]], list(sc.STAGES[:3]))
        self.assertEqual(parsed["counters"]["implement"], 2)
        self.assertEqual(parsed["counters"]["finish-pr"]["A"], 1)
        self.assertEqual(parsed["done_stage"], "plan 3f2a9c1 1")
        self.assertEqual(parsed["resume_stage"], "implement")
        self.assertEqual(parsed["blocked_stage"], "none")
        self.assertEqual(parsed["gate1"], "maint")
        self.assertEqual(parsed["scale"]["signals"], SIGNALS)
        self.assertEqual(parsed["scale"]["reason"], "S6 library chart changed")

    def test_pending_gate_and_scale(self) -> None:
        body = self.good().replace("GATE1: approved by maint", "GATE1: pending")
        body = body.replace(SCALE_LINE, "SCALE: pending")
        parsed = sc.parse(body)
        self.assertIsNone(parsed["gate1"])
        self.assertIsNone(parsed["scale"])

    def test_malformed_bodies(self) -> None:
        good = self.good()
        row = "| issue | PASS | 3f2a9c1 | 1 | 2026-12-01T09:12:44Z |"
        cases = [
            "",
            "text\nmore\nlines",
            good.replace(sc.HEADER, "| a |"),
            good.replace(sc.SEPARATOR, "| - |"),
            good.replace("GATE1: approved by maint\n", ""),
            good.replace(row, "| issue | PASS | 3f2a9c1 | 1 |"),
            good.replace(row, "| nope | PASS | 3f2a9c1 | 1 | 2026-12-01T09:12:44Z |"),
            good.replace(row, "| issue | DONE | 3f2a9c1 | 1 | 2026-12-01T09:12:44Z |"),
            good.replace(row, "| issue | PASS | zz | 1 | 2026-12-01T09:12:44Z |"),
            good.replace(row, "| issue | PASS | 3f2a9c1 | x | 2026-12-01T09:12:44Z |"),
            good.replace(row, row.replace("| 1 |", "| \u00b2 |")),
            good.replace(row, "| issue | PASS | 3f2a9c1 | 1 | now |"),
            good.replace("COUNTERS: issue=1", "COUNTERS: issue=x"),
            good.replace("COUNTERS: issue=1", "COUNTERS: issue=\u00b2"),
            good.replace("finish-pr=A1.B0", "finish-pr=A1.B"),
            good.replace(",finish-pr=", ",other="),
            good.replace("issue=1,plan=1", "plan=1,issue=1"),
            good.replace("GATE1: approved by maint", "GATE1: ok"),
            good.replace("GATE1: approved by maint", "GATE1: approved by a b"),
            good.replace("SCALE: enterprise", "SCALE: huge"),
            good.replace("S7=640", "S7=x"),
            good.replace(" | S6 library chart changed", " | "),
            good.replace("DONE_STAGE: plan 3f2a9c1 1", "DONE_STAGE: nope"),
            good.replace("RESUME_STAGE: implement", "RESUME_STAGE: qa extra"),
        ]
        for index, body in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(sc.StateError):
                sc.parse(body)


class ValidateTests(Base):
    def parsed(self, *records: tuple[str, str, str]) -> dict:
        stages = [
            {
                "stage": n,
                "result": r,
                "head_sha": s,
                "iteration": 1,
                "at": "2026-12-01T09:12:44Z",
            }
            for n, r, s in records
        ]
        return {"stages": stages}

    def test_ancestor_valid_and_not_ancestor_invalid(self) -> None:
        state = self.parsed(("issue", "PASS", SHA_A), ("plan", "PASS", SHA_B))
        verdict = sc.validate(state, "c" * 40, lambda sha, head: sha == SHA_A)
        by_stage = {s["stage"]: s for s in verdict["stages"]}
        self.assertTrue(by_stage["issue"]["valid"])
        self.assertEqual(by_stage["issue"]["reason"], "head is an ancestor of HEAD")
        self.assertFalse(by_stage["plan"]["valid"])
        self.assertEqual(by_stage["plan"]["reason"], "head is not an ancestor of HEAD")
        self.assertEqual(verdict["resume_stage"], "plan")
        self.assertIn("re-run", by_stage["implement"]["reason"])

    def test_review_head_differs_invalidates_review_and_qa(self) -> None:
        head = "c" * 40
        state = self.parsed(
            ("issue", "PASS", SHA_A),
            ("plan", "PASS", SHA_A),
            ("implement", "PASS", SHA_A),
            ("review", "PASS", SHA_B),
            ("qa", "PASS", head[:8]),
        )
        verdict = sc.validate(state, head, lambda sha, head: True)
        by_stage = {s["stage"]: s for s in verdict["stages"]}
        self.assertTrue(by_stage["implement"]["valid"])
        self.assertEqual(by_stage["review"]["reason"], "head differs from HEAD")
        self.assertFalse(by_stage["qa"]["valid"])
        self.assertEqual(verdict["resume_stage"], "review")

    def test_review_and_qa_valid_on_equal_head_and_finish_is_live(self) -> None:
        head = "c" * 40
        names = ("issue", "plan", "implement", "review", "qa", "finish-pr")
        state = self.parsed(*((n, "PASS", head[:7]) for n in names))
        verdict = sc.validate(state, head, lambda sha, head: True)
        by_stage = {s["stage"]: s for s in verdict["stages"]}
        self.assertEqual(by_stage["qa"]["reason"], "head equals HEAD")
        self.assertEqual(verdict["resume_stage"], "finish-pr")
        self.assertIn("live", by_stage["finish-pr"]["reason"])

    def test_missing_and_unfinished_records(self) -> None:
        verdict = sc.validate(None, SHA_A, lambda sha, head: True)
        self.assertEqual(verdict["resume_stage"], "issue")
        self.assertEqual(verdict["stages"][0]["reason"], "no record")
        state = self.parsed(("issue", "IN_PROGRESS", SHA_A))
        verdict = sc.validate(state, SHA_A, lambda sha, head: True)
        self.assertEqual(verdict["stages"][0]["reason"], "result is IN_PROGRESS")

    def test_bad_head_is_refused(self) -> None:
        with self.assertRaises(sc.StateError):
            sc.validate(None, "--upload-pack=x", lambda sha, head: True)


class ReadStateTests(Base):
    def test_comment_none_and_cache_fallback(self) -> None:
        self.assertEqual(
            sc.read_state(REPO, 7, gh.default_runner, None), (None, "none", [])
        )
        cache = self.root / "state" / "7.json"
        sc.sync(
            ledger(),
            REPO,
            gate1_login=None,
            allow_network=True,
            cache=cache,
            runner=gh.default_runner,
        )
        parsed, source, notes = sc.read_state(REPO, 7, gh.default_runner, None)
        self.assertEqual((source, notes), ("comment", []))
        self.assertEqual(parsed["resume_stage"], "implement")
        with mock.patch.dict(os.environ, {"GH_FAKE_FAIL": "1"}):
            parsed, source, notes = sc.read_state(REPO, 7, gh.default_runner, cache)
            self.assertEqual(source, "cache")
            self.assertIn("gh unreachable", notes[0])
            self.assertEqual(parsed["resume_stage"], "implement")
            with self.assertRaises(sc.StateError):
                sc.read_state(REPO, 7, gh.default_runner, None)
            with self.assertRaises(sc.StateError):
                sc.read_state(REPO, 7, gh.default_runner, self.root / "none.json")
            cache.write_text("{}", encoding="utf-8")
            with self.assertRaises(sc.StateError):
                sc.read_state(REPO, 7, gh.default_runner, cache)
            cache.write_text("x", encoding="utf-8")
            with self.assertRaises(sc.StateError):
                sc.read_state(REPO, 7, gh.default_runner, cache)

    def test_a_cache_copy_of_another_issue_or_schema_is_refused(self) -> None:
        cache = self.root / "state" / "7.json"
        sc.sync(
            ledger(),
            REPO,
            gate1_login=None,
            allow_network=True,
            cache=cache,
            runner=gh.default_runner,
        )
        good = json.loads(cache.read_text(encoding="utf-8"))
        with mock.patch.dict(os.environ, {"GH_FAKE_FAIL": "1"}):
            self.assertEqual(
                sc.read_state(REPO, 7, gh.default_runner, cache)[1], "cache"
            )
            for changes, text in (
                ({"issue": 8}, "for issue 8, not 7"),
                ({"issue": True}, "for issue True"),
                ({"issue": "7"}, "for issue 7"),
                ({"schema_version": 2}, "not a state cache copy"),
                ({"schema_version": True}, "not a state cache copy"),
                ({"schema_version": 1.0}, "not a state cache copy"),
                ({"issue": 7.0}, "for issue 7.0"),
                ({"body": 5}, "not a state cache copy"),
            ):
                cache.write_text(json.dumps({**good, **changes}), encoding="utf-8")
                with self.subTest(changes=changes):
                    with self.assertRaisesRegex(sc.StateError, text):
                        sc.read_state(REPO, 7, gh.default_runner, cache)
            for key in ("issue", "schema_version"):
                partial = {k: v for k, v in good.items() if k != key}
                cache.write_text(json.dumps(partial), encoding="utf-8")
                with self.assertRaisesRegex(sc.StateError, "unreadable"):
                    sc.read_state(REPO, 7, gh.default_runner, cache)


class SyncTests(Base):
    def sync(self, data=None, **kwargs):
        kwargs.setdefault("gate1_login", None)
        kwargs.setdefault("allow_network", True)
        kwargs.setdefault("cache", None)
        kwargs.setdefault("runner", gh.default_runner)
        return sc.sync(ledger(data), REPO, **kwargs)

    def test_two_syncs_leave_one_comment(self) -> None:
        cache = self.root / "cache" / "7.json"
        first = self.sync(cache=cache)
        data = ledger_data()
        data["stages"][2] = stage("implement", "PASSED", SHA_B, 2)
        second = self.sync(data, cache=cache)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(len(self.comments()), 1)
        self.assertIn("| implement | PASS |", self.comments()[0]["body"])
        cached = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["body"], self.comments()[0]["body"])

    def test_cache_mirrors_the_posted_body_not_the_local_one(self) -> None:
        cache = self.root / "cache" / "7.json"
        posted = {"id": 5, "created": False, "updated_at": "t", "body": "posted body"}
        with unittest.mock.patch.object(sc.gh, "upsert", return_value=posted):
            self.sync(cache=cache)
        cached = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["body"], "posted body")

    def test_foreign_edit_between_read_and_write_is_a_conflict(self) -> None:
        self.sync()
        reads = []

        def runner(args, stdin=None):
            out = gh.default_runner(args, stdin)
            if "--paginate" in args:
                reads.append(1)
                if len(reads) == 1:
                    comments = self.comments()
                    comments[0]["body"] = f"{sc.MARKER}\nforeign"
                    comments[0]["updated_at"] = "2026-12-13T09:00:00Z"
                    self.set_comments(comments)
            return out

        with self.assertRaises(gh.ConflictError):
            self.sync(runner=runner)
        self.assertEqual(self.comments()[0]["body"], f"{sc.MARKER}\nforeign")
        self.assertEqual(len(self.comments()), 1)

    def test_failed_post_leaves_no_cache_copy(self) -> None:
        self.sync()
        cache = self.root / "cache" / "7.json"
        reads = []

        def runner(args, stdin=None):
            out = gh.default_runner(args, stdin)
            if "--paginate" in args:
                reads.append(1)
                if len(reads) == 1:
                    comments = self.comments()
                    comments[0]["updated_at"] = "2026-12-13T09:00:00Z"
                    self.set_comments(comments)
            return out

        with self.assertRaises(gh.ConflictError):
            self.sync(runner=runner, cache=cache)
        self.assertFalse(cache.exists())

    def test_counters_are_never_lowered(self) -> None:
        data = ledger_data()
        data["counters"] = {"implement": 3, "finish-pr": {"A": 2}}
        self.sync(data)
        low = ledger_data()
        low["counters"] = {"implement": 1, "finish-pr": {"A": 1, "B": 4}}
        result = self.sync(low)
        body = self.comments()[0]["body"]
        self.assertIn("implement=3", body)
        self.assertIn("A2.B4.C0", body)
        self.assertEqual(len(result["degrade_notes"]), 2)

    def test_unreadable_existing_comment_is_replaced_with_a_note(self) -> None:
        self.set_comments(
            [
                {
                    "id": 1,
                    "body": f"{sc.MARKER}\nbroken",
                    "updated_at": "t1",
                    "user": {"login": "bot"},
                }
            ]
        )
        result = self.sync()
        self.assertIn("unreadable", result["degrade_notes"][0])
        self.assertIn("RESUME_STAGE", self.comments()[0]["body"])

    def test_posting_without_the_network_flag_is_refused(self) -> None:
        with self.assertRaises(gh.NetworkRefusedError):
            self.sync(allow_network=False)
        self.assertEqual(self.comments(), [])

    def test_skip_note_is_returned(self) -> None:
        data = ledger_data()
        data["stages"][0] = stage("issue", "SKIPPED")
        self.assertEqual(len(self.sync(data)["degrade_notes"]), 1)


class GitTests(unittest.TestCase):
    def test_real_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            env = {
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.com",
                "HOME": directory,
                "PATH": os.environ["PATH"],
            }

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args],
                    cwd=directory,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()

            git("init", "-q")
            git("commit", "-q", "--allow-empty", "-m", "one")
            first = git("rev-parse", "HEAD")
            git("commit", "-q", "--allow-empty", "-m", "two")
            second = git("rev-parse", "HEAD")
            with mock.patch.dict(os.environ, env), contextlib.chdir(directory):
                self.assertEqual(sc.git_head(), second)
                self.assertTrue(sc.git_is_ancestor(first, second))
                self.assertFalse(sc.git_is_ancestor(second, first))
                self.assertFalse(sc.git_is_ancestor("0" * 40, second))
                with self.assertRaises(sc.StateError):
                    sc.git_is_ancestor(first, "0" * 40)
                self.assertFalse(
                    sc.git_is_ancestor("1234567890abcdef" * 2 + "12345678", second)
                )
            with (
                mock.patch.dict(os.environ, env),
                contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())),
                self.assertRaises(sc.StateError),
            ):
                sc.git_head()

    def test_git_that_cannot_run(self) -> None:
        with (
            mock.patch("subprocess.run", side_effect=OSError("no git")),
            self.assertRaises(sc.StateError),
        ):
            sc.git_head()


class CliTests(Base):
    def test_render_runs_under_isolated_interpreter(self) -> None:
        path = self.write_ledger()
        result = subprocess.run(
            [sys.executable, "-I", str(PLUGIN / "scripts" / "state_comment.py")]
            + ["render", "--ledger", str(path)],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.root,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(sc.MARKER, result.stdout)

    def test_render_parse_sync_resume(self) -> None:
        path = str(self.write_ledger())
        code, out, _ = self.run_main(["render", "--ledger", path])
        self.assertEqual(code, 0)
        self.assertIn("GATE1: pending", out)
        code, out, _ = self.run_main(
            ["render", "--ledger", path, "--gate1-approved-by", "maint"]
        )
        self.assertIn("GATE1: approved by maint", out)
        body_file = self.root / "body.md"
        body_file.write_text(out, encoding="utf-8")
        code, out, _ = self.run_main(["parse", str(body_file)])
        self.assertEqual(json.loads(out)["gate1"], "maint")
        with mock.patch("sys.stdin", io.StringIO(body_file.read_text())):
            code, out, _ = self.run_main(["parse", "-"])
        self.assertEqual(code, 0)
        cache = str(self.root / "cache.json")
        sync = ["sync", "--ledger", path, "--repo", REPO, "--cache", cache]
        code, _, err = self.run_main(sync)
        self.assertEqual(code, 2)
        code, out, _ = self.run_main([*sync, "--allow-network"])
        self.assertEqual((code, json.loads(out)["created"]), (0, True))
        resume = [
            "resume",
            "--allow-network",
            "--repo",
            REPO,
            "--issue",
            "7",
            "--cache",
            cache,
        ]
        ancestor = lambda sha, head: True  # noqa: E731
        code, out, _ = self.run_main([*resume, "--head", "c" * 40], ancestor=ancestor)
        verdict = json.loads(out)
        self.assertEqual((code, verdict["source"]), (0, "comment"))
        self.assertEqual(verdict["resume_stage"], "implement")
        with mock.patch.dict(os.environ, {"GH_FAKE_FAIL": "1"}):
            code, out, err = self.run_main(
                [*resume, "--head", "c" * 40], ancestor=ancestor
            )
        self.assertEqual(json.loads(out)["source"], "cache")
        self.assertIn("degrade: gh unreachable", err)

    def test_resume_seeds_a_missing_ledger_from_the_comment(self) -> None:
        path = self.write_ledger()
        cache = str(self.root / "cache.json")
        sync = ["sync", "--ledger", str(path), "--repo", REPO, "--cache", cache]
        self.assertEqual(self.run_main([*sync, "--allow-network"])[0], 0)
        _, original, _ = self.run_main(["render", "--ledger", str(path)])
        seeded = self.root / "fresh" / "ledger.json"
        resume = [
            "resume",
            "--allow-network",
            "--repo",
            REPO,
            "--issue",
            "7",
            "--head",
            "c" * 40,
        ]
        ancestor = lambda sha, head: True  # noqa: E731
        args = [*resume, "--cache", cache, "--seed-ledger", str(seeded)]
        code, out, _ = self.run_main(args, ancestor=ancestor)
        self.assertEqual((code, json.loads(out)["ledger_seeded"]), (0, True))
        _, again, _ = self.run_main(["render", "--ledger", str(seeded)])
        self.assertEqual(again, original)
        code, out, _ = self.run_main(args, ancestor=ancestor)
        self.assertFalse(json.loads(out)["ledger_seeded"])
        self.assertEqual(sc.load_ledger(seeded)["issue"], 7)

    def test_seed_maps_every_outward_result_back(self) -> None:
        rows = [
            {
                "stage": n,
                "result": r,
                "head_sha": "a" * 7,
                "iteration": 1,
                "at": "2026-01-01T00:00:00Z",
            }
            for n, r in (
                ("issue", "PASS"),
                ("plan", "ESCALATED"),
                ("implement", "IN_PROGRESS"),
            )
        ]
        parsed = {
            "stages": rows,
            "counters": sc.load_ledger(self.write_ledger())["counters"],
            "scale": None,
        }
        target = self.root / "seed.json"
        self.assertTrue(sc.seed_ledger(parsed, 7, target))
        states = [r["state"] for r in sc.load_ledger(target)["stages"]]
        self.assertEqual(states, ["PASSED", "FAILED", "IN_PROGRESS"])

    def test_seed_never_replaces_a_ledger_created_meanwhile(self) -> None:
        parsed = {
            "stages": [],
            "counters": sc.load_ledger(self.write_ledger())["counters"],
            "scale": None,
        }
        target = self.root / "race" / "ledger.json"
        real = tempfile.mkstemp

        def racing(*args: object, **kwargs: object) -> tuple[int, str]:
            made = real(*args, **kwargs)
            target.write_text('{"concurrent": true}\n', encoding="utf-8")
            return made

        with mock.patch.object(sc.tempfile, "mkstemp", racing):
            self.assertFalse(sc.seed_ledger(parsed, 7, target))
        self.assertEqual(target.read_text(encoding="utf-8"), '{"concurrent": true}\n')
        self.assertEqual([p.name for p in target.parent.iterdir()], ["ledger.json"])

    def seed_parsed(self) -> dict[str, object]:
        return {
            "stages": [],
            "counters": sc.load_ledger(self.write_ledger())["counters"],
            "scale": None,
        }

    def test_seed_falls_back_to_exclusive_create_without_hard_links(self) -> None:
        target = self.root / "nolink" / "ledger.json"
        with mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")):
            self.assertTrue(sc.seed_ledger(self.seed_parsed(), 7, target))
        self.assertEqual(sc.load_ledger(target)["issue"], 7)
        self.assertEqual([p.name for p in target.parent.iterdir()], ["ledger.json"])

    def test_seed_fallback_loses_the_race_quietly(self) -> None:
        target = self.root / "nolink-race" / "ledger.json"
        real = tempfile.mkstemp

        def racing(*args: object, **kwargs: object) -> tuple[int, str]:
            made = real(*args, **kwargs)
            target.write_text('{"concurrent": true}\n', encoding="utf-8")
            return made

        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            mock.patch.object(sc.tempfile, "mkstemp", racing),
        ):
            self.assertFalse(sc.seed_ledger(self.seed_parsed(), 7, target))
        self.assertEqual(target.read_text(encoding="utf-8"), '{"concurrent": true}\n')
        self.assertEqual([p.name for p in target.parent.iterdir()], ["ledger.json"])

    def test_seed_fallback_never_shows_a_partial_ledger(self) -> None:
        target = self.root / "nolink-atomic" / "ledger.json"
        target.parent.mkdir()
        seen: list[bool] = []
        real_replace = os.replace

        def replace(src: object, dst: object) -> None:
            seen.append(Path(str(dst)).exists())
            real_replace(src, dst)  # type: ignore[arg-type]

        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            mock.patch.object(sc.os, "replace", replace),
        ):
            self.assertTrue(sc.seed_ledger(self.seed_parsed(), 7, target))
        self.assertEqual(seen, [False])
        self.assertEqual(sc.load_ledger(target)["issue"], 7)

    def test_seed_fallback_yields_when_the_ledger_already_exists(self) -> None:
        target = self.root / "nolink-lock" / "ledger.json"
        target.parent.mkdir()
        lock = target.with_name("ledger.json.lock")
        lock.write_text("", encoding="utf-8")
        target.write_text("{}", encoding="utf-8")
        self.assertFalse(sc._create_without_link(target, "x"))
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")
        self.assertTrue(lock.exists())

    def test_seed_fallback_names_a_held_or_stale_lock(self) -> None:
        target = self.root / "nolink-stale" / "ledger.json"
        target.parent.mkdir()
        lock = target.with_name("ledger.json.lock")
        lock.write_text("", encoding="utf-8")
        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            self.assertRaisesRegex(
                sc.StateError, "ledger.json.lock is held or stale; remove it"
            ),
        ):
            sc.seed_ledger(self.seed_parsed(), 7, target)
        self.assertFalse(target.exists())
        self.assertTrue(lock.exists())

    def test_seed_fallback_closes_the_descriptor_when_fdopen_fails(self) -> None:
        target = self.root / "nolink-fd" / "ledger.json"
        real_fdopen = os.fdopen
        calls: list[int] = []

        def failing(fd: int, *args: object, **kwargs: object) -> object:
            calls.append(fd)
            if len(calls) == 2:
                raise OSError("fdopen failed")
            return real_fdopen(fd, *args, **kwargs)  # type: ignore[call-overload]

        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            mock.patch.object(sc.os, "fdopen", failing),
            self.assertRaises(OSError),
        ):
            sc.seed_ledger(self.seed_parsed(), 7, target)
        with self.assertRaises(OSError):
            os.fstat(calls[1])
        self.assertFalse(target.exists())

    def test_seed_fallback_removes_the_partial_file_when_the_write_fails(self) -> None:
        target = self.root / "nolink-write" / "ledger.json"

        class Broken:
            def __enter__(self) -> "Broken":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def write(self, text: str) -> int:
                raise OSError("disk full")

        real_fdopen = os.fdopen
        calls: list[int] = []

        def fdopen(fd: int, *args: object, **kwargs: object) -> object:
            calls.append(fd)
            if len(calls) == 2:
                os.close(fd)
                return Broken()
            return real_fdopen(fd, *args, **kwargs)  # type: ignore[call-overload]

        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            mock.patch.object(sc.os, "fdopen", fdopen),
            self.assertRaises(OSError),
        ):
            sc.seed_ledger(self.seed_parsed(), 7, target)
        self.assertFalse(target.exists())

    def test_seed_fallback_surfaces_the_original_error_when_unlink_fails(self) -> None:
        target = self.root / "nolink-unlink" / "ledger.json"
        real_unlink = os.unlink

        class Broken:
            def __enter__(self) -> "Broken":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def write(self, text: str) -> int:
                raise OSError("disk full")

        def fdopen(fd: int, *args: object, **kwargs: object) -> object:
            os.close(fd)
            return Broken()

        def unlink(path: object) -> None:
            if Path(str(path)) == target:
                raise FileNotFoundError(2, "gone")
            real_unlink(path)  # type: ignore[arg-type]

        with (
            mock.patch.object(sc.os, "link", side_effect=PermissionError(1, "EPERM")),
            mock.patch.object(sc.os, "fdopen", fdopen),
            mock.patch.object(sc.os, "unlink", unlink),
            self.assertRaises(OSError) as raised,
        ):
            sc._create_without_link(target.parent.mkdir() or target, "x")
        self.assertEqual(str(raised.exception), "disk full")

    def test_resume_reads_head_from_git(self) -> None:
        with mock.patch.object(sc, "git_head", return_value="d" * 40):
            code, out, _ = self.run_main(
                ["resume", "--allow-network", "--repo", REPO, "--issue", "7"],
                ancestor=lambda sha, head: True,
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["source"], "none")

    def test_failures_map_to_exit_codes(self) -> None:
        code, _, err = self.run_main(["render", "--ledger", str(self.root / "x")])
        self.assertEqual(code, 1)
        self.assertIn("state_comment:", err)
        path = str(self.write_ledger())
        with mock.patch.dict(os.environ, {"GH_FAKE_FAIL": "1"}):
            code, _, _ = self.run_main(
                ["sync", "--ledger", path, "--repo", REPO, "--allow-network"]
            )
        self.assertEqual(code, 1)
        with mock.patch.object(sc, "sync", side_effect=gh.ConflictError("moved")):
            code, _, err = self.run_main(
                ["sync", "--ledger", path, "--repo", REPO, "--allow-network"]
            )
        self.assertEqual(code, 3)
        self.assertIn("conflict", err)

    def test_script_entrypoint(self) -> None:
        argv = ["state_comment.py", "render", "--ledger", str(self.write_ledger())]
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit) as stopped,
        ):
            runpy.run_path(
                str(PLUGIN / "scripts" / "state_comment.py"), run_name="__main__"
            )
        self.assertEqual(stopped.exception.code, 0)
        self.assertIn(sc.MARKER, out.getvalue())


if __name__ == "__main__":
    unittest.main()
