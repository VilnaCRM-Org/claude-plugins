"""Tests of the drill-evidence reader and the row DE (Story 8.13, FR-66)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import allowlist  # noqa: E402
import drill_evidence  # noqa: E402
import hosting_scope  # noqa: E402
from gh_comments import GhError  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "drill_evidence.py"
NOW = "2026-12-20T12:00:00Z"
CLUSTER = "prod"

PROFILE = """\
drills:
  pitr-restore:
    components:
      - C-31
    records:
      - artifact: pitr-manual
        max_age_days: 30
        required_from: P1
      - artifact: pitr-weekly
        max_age_days: 7
        required_from: P3
  etcd-restore:
    components:
      - C-08
    records:
      - artifact: etcd-drill
        max_age_days: 7
        required_from: P1
"""


def record(drill: str, days: float, **over: object) -> dict:
    finished = (
        datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp() - days * 86400
    )
    stamp = datetime.fromtimestamp(finished, timezone.utc).isoformat()
    base = {
        "drill": drill,
        "component": "C-31" if drill == "pitr-restore" else "C-08",
        "cluster": CLUSTER,
        "started_at": stamp,
        "finished_at": stamp,
        "result": "pass",
        "rto_seconds": 600,
        "rpo_seconds": 60,
    }
    base.update(over)
    return base


def art(ident: int, name: str, **over: object) -> dict:
    """A listing entry of an artifact built by a run of the trusted branch."""
    base = {
        "id": ident,
        "name": name,
        "workflow_run": {
            "head_branch": "main",
            "repository_id": 7,
            "head_repository_id": 7,
        },
    }
    base.update(over)
    return base


def run_cli(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = drill_evidence.main(list(arguments))
    return code, out.getvalue(), err.getvalue()


def make_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class Workspace(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profile = self.root / "profile.yml"
        self.profile.write_text(PROFILE, encoding="utf-8")
        self.records = self.root / "records"

    def put(self, artifact: str, data: object, name: str = "record.json") -> None:
        target = self.records / artifact
        target.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data)
        (target / name).write_text(text, encoding="utf-8")

    def check(self, phase: str, components: str, cluster: str = CLUSTER, now=NOW):
        return run_cli(
            "check", str(self.profile), str(self.records), cluster, now, phase,
            components,
        )  # fmt: skip


class CheckTests(Workspace):
    def test_a_bad_now_is_a_usage_error(self):
        self.put("pitr-manual", record("pitr-restore", 3))
        code, out, err = self.check("P1", "C-31", now="notadate")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("NOW: not an ISO 8601 timestamp", err)
        self.assertNotIn("bad drill record", err)

    def test_a_record_finished_after_now_counts_as_fresh(self):
        self.put("pitr-manual", record("pitr-restore", -1))
        code, out, _ = self.check("P1", "C-31")
        self.assertEqual(code, 0)
        self.assertIn("DE pitr-restore [pitr-manual]: pass", out)

    def test_a_failing_record_finished_after_now_is_failed(self):
        self.put("pitr-manual", record("pitr-restore", -1, result="fail"))
        code, out, _ = self.check("P1", "C-31")
        self.assertEqual(code, 1)
        self.assertIn(": failed", out)

    def test_a_record_started_after_it_finished_is_refused(self):
        self.put(
            "pitr-manual",
            record("pitr-restore", 3, started_at="2026-12-19T12:00:00+00:00"),
        )
        code, _, err = self.check("P1", "C-31")
        self.assertEqual(code, 1)
        self.assertIn("started_at: is after finished_at", err)

    def test_fresh_passing_record_passes(self):
        self.put("pitr-manual", record("pitr-restore", 3))
        code, out, _ = self.check("P1", "C-31")
        self.assertEqual(code, 0)
        self.assertIn("DE pitr-restore [pitr-manual]: pass", out)

    def test_age_boundary_is_seven_days_inclusive(self):
        self.put("etcd-drill", record("etcd-restore", 3))
        self.assertEqual(self.check("P1", "C-08")[0], 0)
        self.put("etcd-drill", record("etcd-restore", 7))
        self.assertEqual(self.check("P1", "C-08")[0], 0)
        self.put("etcd-drill", record("etcd-restore", 9))
        code, out, _ = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn("not run (drill evidence missing)", out)

    def test_same_result_on_two_runs_with_the_same_clock(self):
        self.put("etcd-drill", record("etcd-restore", 9))
        self.assertEqual(self.check("P1", "C-08"), self.check("P1", "C-08"))

    def test_missing_artifact_gives_the_missing_reason(self):
        code, out, _ = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn(drill_evidence.MISSING, out)

    def test_record_for_another_cluster_gives_the_missing_reason(self):
        self.put("etcd-drill", record("etcd-restore", 1, cluster="test"))
        code, out, _ = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn(drill_evidence.MISSING, out)

    def test_record_for_another_component_gives_the_missing_reason(self):
        self.put("etcd-drill", record("etcd-restore", 1, component="C-31"))
        self.assertIn(drill_evidence.MISSING, self.check("P1", "C-08")[1])

    def test_record_of_another_drill_gives_the_missing_reason(self):
        self.put("etcd-drill", record("node-loss", 1))
        self.assertIn(drill_evidence.MISSING, self.check("P1", "C-08")[1])

    def test_fail_record_is_failed(self):
        self.put("etcd-drill", record("etcd-restore", 1, result="fail"))
        code, out, _ = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn(": failed", out)

    def test_stale_fail_record_is_missing_not_failed(self):
        self.put("etcd-drill", record("etcd-restore", 20, result="fail"))
        self.assertIn(drill_evidence.MISSING, self.check("P1", "C-08")[1])

    def test_newer_record_of_another_cluster_does_not_hide_a_fresh_one(self):
        self.put("etcd-drill", record("etcd-restore", 3), "mine.json")
        self.put("etcd-drill", record("etcd-restore", 1, cluster="test"), "other.json")
        self.assertEqual(self.check("P1", "C-08")[0], 0)

    def test_newer_record_of_another_component_does_not_hide_a_fresh_one(self):
        self.put("etcd-drill", record("etcd-restore", 3), "mine.json")
        self.put(
            "etcd-drill", record("etcd-restore", 1, component="C-31"), "other.json"
        )
        self.assertEqual(self.check("P1", "C-08")[0], 0)

    def test_a_record_for_an_untouched_sibling_component_does_not_count(self):
        drills = {
            "pitr-restore": {
                "components": ["C-29", "C-31"],
                "records": [
                    {"artifact": "pitr", "max_age_days": 7, "required_from": "P1"}
                ],
            }
        }
        self.put("pitr", record("pitr-restore", 1, component="C-29"))
        now = drill_evidence.parse_time(NOW, "NOW")
        verdicts = drill_evidence.check(
            drills, self.records, CLUSTER, now, "P1", ["C-31"]
        )
        self.assertEqual([v.outcome for v in verdicts], [drill_evidence.MISSING])
        self.put("pitr", record("pitr-restore", 1, component="C-31"), "mine.json")
        verdicts = drill_evidence.check(
            drills, self.records, CLUSTER, now, "P1", ["C-31"]
        )
        self.assertEqual([v.outcome for v in verdicts], [drill_evidence.PASSED])

    def test_z_suffix_is_normalised_before_parsing(self):
        seen: list[str] = []
        real = drill_evidence.datetime

        class Spy:
            @staticmethod
            def fromisoformat(text: str):
                seen.append(text)
                return real.fromisoformat(text)

        with unittest.mock.patch.object(drill_evidence, "datetime", Spy):
            parsed = drill_evidence.parse_time("2026-12-20T12:00:00Z", "NOW")
            drill_evidence.parse_time("2026-12-20T12:00:00z", "NOW")
        self.assertEqual(seen, ["2026-12-20T12:00:00+00:00"] * 2)
        self.assertEqual(parsed.utcoffset().total_seconds(), 0)

    def test_newest_record_of_the_drill_wins(self):
        self.put("etcd-drill", record("etcd-restore", 20), "old.json")
        self.put("etcd-drill", record("etcd-restore", 1), "new.json")
        self.assertEqual(self.check("P1", "C-08")[0], 0)

    def test_missing_field_exits_one_naming_it(self):
        bad = record("etcd-restore", 1)
        del bad["rpo_seconds"]
        self.put("etcd-drill", bad)
        code, _, err = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn("rpo_seconds", err)

    def test_every_field_is_required(self):
        for field in drill_evidence.RECORD_FIELDS:
            bad = record("etcd-restore", 1)
            del bad[field]
            self.put("etcd-drill", bad)
            code, _, err = self.check("P1", "C-08")
            self.assertEqual(code, 1, field)
            self.assertIn(field, err)

    def test_malformed_fields_exit_one(self):
        cases = (
            ("cluster", ""),
            ("component", 5),
            ("finished_at", "yesterday"),
            ("started_at", "soon"),
            ("result", "maybe"),
            ("rto_seconds", -1),
            ("rpo_seconds", True),
            ("rto_seconds", "10"),
        )
        for field, value in cases:
            self.put("etcd-drill", record("etcd-restore", 1, **{field: value}))
            code, _, err = self.check("P1", "C-08")
            self.assertEqual(code, 1, field)
            self.assertIn(field, err)

    def test_non_object_and_bad_json_exit_one(self):
        self.put("etcd-drill", "[1]")
        self.assertIn("record", self.check("P1", "C-08")[2])
        self.put("etcd-drill", "{nope")
        code, _, err = self.check("P1", "C-08")
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", err)

    def test_zoneless_timestamp_counts_as_utc(self):
        self.put(
            "etcd-drill", record("etcd-restore", 1, finished_at="2026-12-19T12:00:00")
        )
        self.assertEqual(self.check("P1", "C-08", now="2026-12-20T12:00:00")[0], 0)

    def test_p1_change_asks_for_the_manual_record_only(self):
        self.put("pitr-manual", record("pitr-restore", 3))
        code, out, _ = self.check("P1", "C-31")
        self.assertEqual(code, 0)
        self.assertNotIn("pitr-weekly", out)

    def test_p3_change_checks_both_records_each_against_its_own_artifact(self):
        self.put("pitr-manual", record("pitr-restore", 20))
        self.put("pitr-weekly", record("pitr-restore", 9))
        code, out, _ = self.check("P3", "C-31")
        self.assertEqual(code, 1)
        self.assertIn("[pitr-manual]: pass", out)
        self.assertIn("[pitr-weekly]: not run (drill evidence missing)", out)
        self.put("pitr-weekly", record("pitr-restore", 5))
        self.assertEqual(self.check("P3", "C-31")[0], 0)

    def test_drill_not_required_before_its_phase(self):
        code, out, _ = self.check("P0", "C-31")
        self.assertEqual(code, 0)
        self.assertIn(drill_evidence.NOT_APPLICABLE, out)

    def test_no_component_needing_a_drill_is_not_applicable(self):
        code, out, _ = self.check("P4", "C-02,C-03")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "DE: not run (not applicable)")

    def test_usage_errors_exit_two(self):
        self.assertEqual(self.check("P9", "C-08")[0], 2)
        self.assertEqual(self.check("P1", "C-08", now="never")[0], 2)
        self.profile.write_text("other: 1\n", encoding="utf-8")
        self.assertEqual(self.check("P1", "C-08")[0], 2)
        self.profile.unlink()
        self.assertEqual(self.check("P1", "C-08")[0], 2)

    def test_bad_profile_drill_entries_exit_two(self):
        bad_profiles = (
            "drills:\n  etcd-restore:\n    components:\n      - C-08\n",
            "drills:\n  etcd-restore: 1\n",
            "drills:\n  etcd-restore:\n    components: C-08\n    records: []\n",
            self._profile_with("artifact: ../x"),
            self._profile_with(
                "artifact: a..b", "max_age_days: 7", "required_from: P1"
            ),
            self._profile_with(
                "artifact: a", "max_age_days: true", "required_from: P1"
            ),
            self._profile_with("artifact: 5"),
            self._profile_with("artifact: a", "max_age_days: 0", "required_from: P1"),
            self._profile_with(
                "artifact: a\n        max_age_days: 7\n        required_from: P9"
            ),
        )
        for text in bad_profiles:
            self.profile.write_text(text, encoding="utf-8")
            self.assertEqual(self.check("P1", "C-08")[0], 2, text)
            # The reader defends itself when it is handed an unvalidated mapping.
            raw = drill_evidence.miniyaml.loads(text)["drills"]
            now = drill_evidence.parse_time(NOW, "NOW")
            with self.assertRaises(ValueError, msg=text):
                drill_evidence.check(raw, self.records, CLUSTER, now, "P1", ["C-08"])

    @staticmethod
    def _profile_with(*fields: str) -> str:
        lines = [f"      {'- ' if i == 0 else '  '}{f}" for i, f in enumerate(fields)]
        head = "drills:\n  etcd-restore:\n    components:\n      - C-08\n"
        return head + "    records:\n" + "\n".join(lines) + "\n"

    def test_non_mapping_record_is_refused(self):
        self.profile.write_text(
            "drills:\n  etcd-restore:\n    components:\n      - C-08\n"
            "    records:\n      - just-text\n",
            encoding="utf-8",
        )
        self.assertEqual(self.check("P1", "C-08")[0], 2)
        raw = drill_evidence.miniyaml.loads(self.profile.read_text())["drills"]
        now = drill_evidence.parse_time(NOW, "NOW")
        with self.assertRaises(ValueError):
            drill_evidence.check(raw, self.records, CLUSTER, now, "P1", ["C-08"])


class FakeGh:
    """A fake ``gh`` that serves listings and zips and records every call."""

    def __init__(self, artifacts: list[dict], zips: dict[int, bytes]):
        self.artifacts = artifacts
        self.zips = zips
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> bytes:
        self.calls.append(args)
        path = args[-1]
        if path.endswith("/zip"):
            return self.zips[int(path.split("/")[-2])]
        name = path.split("name=")[1].split("&")[0]
        listed = [a for a in self.artifacts if a["name"] == name]
        return json.dumps({"artifacts": listed}).encode()


class FetchTests(Workspace):
    def drills(self) -> dict:
        return drill_evidence.load_drills(self.profile)

    def test_fetch_uses_get_calls_only_and_unpacks_below_out(self):
        gh = FakeGh(
            [
                art(1, "pitr-manual"),
                art(4, "pitr-manual"),
                art(5, "pitr-manual", expired=True),
                art(2, "pitr-weekly"),
                art(3, "etcd-drill"),
            ],
            {
                1: make_zip({"old.json": b"{}"}),
                4: make_zip({"record.json": b"{}"}),
                2: make_zip({"record.json": b"{}"}),
                3: make_zip({"record.json": b"{}"}),
            },
        )
        out = self.root / "out"
        fetched, missing = drill_evidence.fetch("o/r", self.drills(), out, gh)
        self.assertEqual(fetched, ["pitr-manual", "pitr-weekly", "etcd-drill"])
        self.assertEqual(missing, [])
        self.assertTrue((out / "pitr-manual" / "record.json").is_file())
        self.assertFalse((out / "pitr-manual" / "old.json").exists())
        for call in gh.calls:
            self.assertEqual(call[:3], ["api", "--method", "GET"])

    def test_zip_entry_escaping_the_output_unpacks_nothing(self):
        gh = FakeGh(
            [art(1, "pitr-manual")],
            {1: make_zip({"ok.json": b"{}", "../escape.json": b"{}"})},
        )
        out = self.root / "out"
        with self.assertRaises(drill_evidence.hosting_scope.UnsafeZipError):
            drill_evidence.fetch("o/r", self.drills(), out, gh)
        self.assertFalse((self.root / "escape.json").exists())
        self.assertFalse((out / "pitr-manual" / "ok.json").exists())

    def test_a_symbolic_link_as_out_is_refused_before_any_request(self):
        outside = self.root / "outside"
        outside.mkdir()
        out = self.root / "out"
        out.symlink_to(outside, target_is_directory=True)
        gh = FakeGh([art(1, "pitr-manual")], {1: make_zip({"record.json": b"{}"})})
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            drill_evidence.fetch("o/r", self.drills(), out, gh)
        self.assertEqual(gh.calls, [])
        self.assertEqual(list(outside.iterdir()), [])
        out.unlink()
        out.symlink_to(outside / "missing")
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            drill_evidence.fetch("o/r", self.drills(), out, gh)

    def test_a_symbolic_link_parent_of_out_is_refused_before_any_request(self):
        outside = self.root / "outside-parent"
        outside.mkdir()
        parent = self.root / "linked"
        parent.symlink_to(outside, target_is_directory=True)
        gh = FakeGh([art(1, "pitr-manual")], {1: make_zip({"record.json": b"{}"})})
        with self.assertRaisesRegex(ValueError, "below a symbolic link"):
            drill_evidence.fetch("o/r", self.drills(), parent / "new" / "out", gh)
        self.assertEqual(gh.calls, [])
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_dotdot_part_after_a_link_is_refused_before_any_request(self):
        outside = self.root / "outside-dotdot"
        outside.mkdir()
        evil = self.root / "evil"
        evil.symlink_to(outside, target_is_directory=True)
        gh = FakeGh([art(1, "pitr-manual")], {1: make_zip({"record.json": b"{}"})})
        with self.assertRaisesRegex(ValueError, "'..' part"):
            drill_evidence.fetch("o/r", self.drills(), evil / ".." / "x", gh)
        with self.assertRaisesRegex(ValueError, "'..' part"):
            drill_evidence.fetch("o/r", self.drills(), Path("evil/../x"), gh)
        self.assertEqual(gh.calls, [])
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_link_below_the_working_directory_is_found_and_a_plain_path_is_not(self):
        real = self.root / "real-work"
        (real / "inner").mkdir(parents=True)
        (real / "plain").mkdir()
        link = self.root / "link-work"
        link.symlink_to(real, target_is_directory=True)
        self.assertEqual(hosting_scope.symlinked_part(link / "out"), link)
        self.assertIsNone(hosting_scope.symlinked_part(real / "plain" / "out"))
        previous = os.getcwd()
        os.chdir(real)
        try:
            self.assertIsNone(hosting_scope.symlinked_part(Path("plain") / "out"))
            (real / "inner" / "ln").symlink_to(real, target_is_directory=True)
            self.assertEqual(
                hosting_scope.symlinked_part(Path("inner") / "ln" / "out"),
                real / "inner" / "ln",
            )
        finally:
            os.chdir(previous)

    def test_missing_artifact_is_reported(self):
        gh = FakeGh([], {})
        fetched, missing = drill_evidence.fetch(
            "o/r", self.drills(), self.root / "o", gh
        )
        self.assertEqual(fetched, [])
        self.assertEqual(missing, ["pitr-manual", "pitr-weekly", "etcd-drill"])

    def test_paging_goes_on_until_the_artifact_is_found(self):
        hs = drill_evidence.hosting_scope
        pages = [
            [{"id": i, "name": "other"} for i in range(hs.PAGE_SIZE)],
            [art(900, "pitr-manual")],
        ]

        def gh(args: list[str]) -> bytes:
            path = args[-1]
            if path.endswith("/zip"):
                return make_zip({"record.json": b"{}"})
            page = 2 if "&page=2" in path else 1
            return json.dumps({"artifacts": pages[page - 1]}).encode()

        self.assertEqual(drill_evidence._newest_id(gh, "o/r", "pitr-manual"), 900)

    def test_paging_stops_at_the_page_limit(self):
        hs = drill_evidence.hosting_scope

        def gh(_args: list[str]) -> bytes:
            full = [{"id": i, "name": "other"} for i in range(hs.PAGE_SIZE)]
            return json.dumps({"artifacts": full}).encode()

        self.assertIsNone(drill_evidence._newest_id(gh, "o/r", "pitr-manual"))

    def test_only_artifacts_of_the_trusted_run_count(self):
        bad = [
            art(10, "pitr-manual", workflow_run={"head_branch": "feat"}),
            art(11, "pitr-manual", workflow_run=None),
            art(12, "pitr-manual", workflow_run={
                "head_branch": "main", "head_repository_id": 99}),
            art(13, "pitr-manual", workflow_run={
                "head_branch": "main", "repository_id": None,
                "head_repository_id": None}),
            art(14, "pitr-manual", workflow_run={
                "head_branch": "main", "head_repository_id": 7}),
            "not a mapping",
        ]  # fmt: skip
        self.assertIsNone(drill_evidence.find_newest(bad, "pitr-manual"))
        good = [*bad, art(3, "pitr-manual")]
        self.assertEqual(drill_evidence.find_newest(good, "pitr-manual"), 3)
        self.assertIsNone(drill_evidence.find_newest(good, "pitr-manual", "other"))

    def test_github_shaped_listing_finds_the_main_run_artifact(self):
        listing = {
            "total_count": 1,
            "artifacts": [
                {
                    "id": 5,
                    "name": "pitr-manual",
                    "expired": False,
                    "workflow_run": {
                        "id": 123,
                        "repository_id": 42,
                        "head_repository_id": 42,
                        "head_branch": "main",
                        "head_sha": "a" * 40,
                    },
                }
            ],
        }
        self.assertEqual(
            drill_evidence.find_newest(listing["artifacts"], "pitr-manual"), 5
        )

    def test_forged_newer_artifact_of_another_branch_is_ignored(self):
        gh = FakeGh(
            [
                art(9, "etcd-drill", workflow_run={"head_branch": "evil",
                                                   "repository_id": 7,
                                                   "head_repository_id": 7}),
                art(3, "etcd-drill"),
            ],
            {3: make_zip({"record.json": b"{}"})},
        )  # fmt: skip
        drills = {"etcd-restore": self.drills()["etcd-restore"]}
        fetched, _ = drill_evidence.fetch("o/r", drills, self.root / "o", gh)
        self.assertEqual(fetched, ["etcd-drill"])
        self.assertTrue((self.root / "o" / "etcd-drill" / "record.json").is_file())

    def test_branch_is_validated_and_selectable(self):
        gh = FakeGh([], {})
        for branch in ("", "a..b", "x y"):
            with self.assertRaises(ValueError):
                drill_evidence.fetch(
                    "o/r", self.drills(), self.root / "o", gh, branch=branch
                )
        code, out, _ = self.cli("--allow-network", "--branch", "release/1")
        self.assertEqual(code, 1)
        self.assertIn("drill evidence missing", out)

    def test_fetch_downloads_the_artifact_of_the_selected_branch(self):
        def on(branch: str) -> dict:
            return {"head_branch": branch, "repository_id": 7, "head_repository_id": 7}

        gh = FakeGh(
            [
                art(9, "etcd-drill", workflow_run=on("main")),
                art(3, "etcd-drill", workflow_run=on("release/1")),
            ],
            {3: make_zip({"record.json": b"{}"}), 9: make_zip({"other.json": b"{}"})},
        )
        drills = {"etcd-restore": self.drills()["etcd-restore"]}
        fetched, _ = drill_evidence.fetch(
            "o/r", drills, self.root / "o", gh, branch="release/1"
        )
        self.assertEqual(fetched, ["etcd-drill"])
        self.assertTrue((self.root / "o" / "etcd-drill" / "record.json").is_file())
        self.assertFalse((self.root / "o" / "etcd-drill" / "other.json").exists())

    def test_symbolic_link_member_unpacks_nothing(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("ok.json", b"{}")
            link = zipfile.ZipInfo("link.json")
            link.external_attr = 0o120777 << 16
            archive.writestr(link, "/etc/passwd")
        gh = FakeGh([art(1, "pitr-manual")], {1: buffer.getvalue()})
        out = self.root / "out"
        with self.assertRaises(drill_evidence.hosting_scope.UnsafeZipError):
            drill_evidence.fetch("o/r", self.drills(), out, gh)
        self.assertFalse((out / "pitr-manual" / "ok.json").exists())
        self.assertFalse((out / "pitr-manual" / "link.json").exists())

    def test_load_drills_refuses_empty_or_incomplete_blocks(self):
        for text in (
            "drills: {}\n",
            "drills:\n  pitr-restore: {}\n",
            "drills:\n  pitr-restore:\n    components: [C-31]\n",
            "drills:\n  node-loss:\n    components: [C-05]\n    records: []\n",
        ):
            self.profile.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError, msg=text):
                drill_evidence.load_drills(self.profile)
            self.assertEqual(self.check("P1", "C-31")[0], 2, text)

    def test_fetch_validates_repo_and_out(self):
        gh = FakeGh([], {})
        for repo in ("nope", "a/../b", "../x"):
            with self.assertRaises(ValueError):
                drill_evidence.fetch(repo, self.drills(), self.root / "o", gh)
        busy = self.root / "busy"
        busy.mkdir()
        (busy / "x").write_text("x")
        with self.assertRaises(ValueError):
            drill_evidence.fetch("o/r", self.drills(), busy, gh)
        with self.assertRaises(ValueError):
            drill_evidence.fetch("o/r", self.drills(), busy / "x", gh)

    def test_fetch_on_a_non_posix_system_is_refused_before_any_request(self):
        gh = FakeGh([], {})
        with unittest.mock.patch.object(hosting_scope.os, "name", "nt"):
            with self.assertRaisesRegex(ValueError, "POSIX"):
                drill_evidence.fetch("o/r", self.drills(), self.root / "o", gh)
        self.assertEqual(gh.calls, [])

    def test_two_drills_sharing_an_artifact_fetch_it_once(self):
        drills = {
            "pitr-restore": {"components": ["C-31"], "records": [
                {"artifact": "same", "max_age_days": 7, "required_from": "P1"}]},
            "node-loss": {"components": ["C-05"], "records": [
                {"artifact": "same", "max_age_days": 7, "required_from": "P1"}]},
        }  # fmt: skip
        gh = FakeGh([art(1, "same")], {1: make_zip({"r.json": b"{}"})})
        fetched, _ = drill_evidence.fetch("o/r", drills, self.root / "o", gh)
        self.assertEqual(fetched, ["same"])

    def cli(self, *extra: str, runner=None):
        args = ["fetch", "--repo", "o/r", "--profile", str(self.profile)]
        args += ["--out", str(self.root / "out"), *extra]
        with unittest.mock.patch.object(
            drill_evidence.hosting_scope, "default_runner", runner or FakeGh([], {})
        ):
            return run_cli(*args)

    def test_cli_needs_allow_network(self):
        code, _, err = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)

    def test_cli_missing_artifacts_exit_one(self):
        code, out, _ = self.cli("--allow-network")
        self.assertEqual(code, 1)
        self.assertIn("pitr-manual: not run (drill evidence missing)", out)

    def test_cli_success_exits_zero(self):
        gh = FakeGh(
            [
                art(i, n)
                for i, n in enumerate(("pitr-manual", "pitr-weekly", "etcd-drill"), 1)
            ],
            {i: make_zip({"r.json": b"{}"}) for i in (1, 2, 3)},
        )
        code, out, _ = self.cli("--allow-network", runner=gh)
        self.assertEqual(code, 0)
        self.assertIn("unpacked 3 drill artifact(s)", out)

    def test_cli_escape_entry_exits_one(self):
        gh = FakeGh(
            [art(1, "pitr-manual")],
            {1: make_zip({"../escape.json": b"{}"})},
        )
        code, _, err = self.cli("--allow-network", runner=gh)
        self.assertEqual(code, 1)
        self.assertIn("unusable drill artifact", err)
        self.assertFalse((self.root / "escape.json").exists())

    def test_cli_bad_zip_exits_one(self):
        gh = FakeGh([art(1, "pitr-manual")], {1: b"not a zip"})
        self.assertEqual(self.cli("--allow-network", runner=gh)[0], 1)

    def test_cli_gh_error_exits_two(self):
        def broken(_args: list[str]) -> bytes:
            raise GhError("gh is down")

        code, _, err = self.cli("--allow-network", runner=broken)
        self.assertEqual(code, 2)
        self.assertIn("cannot fetch", err)

    def test_cli_bad_profile_exits_two(self):
        self.profile.write_text("x: 1\n", encoding="utf-8")
        self.assertEqual(self.cli("--allow-network")[0], 2)


class NoDispatchTests(unittest.TestCase):
    def test_script_contains_no_dispatch_or_write_call(self):
        text = SCRIPT.read_text(encoding="utf-8").lower()
        for needle in ("workflow run", "dispatch", "post", "--method put", "-f "):
            self.assertNotIn(needle, text)
        self.assertEqual(text.count("--method"), text.count('"--method",\n'))

    def test_allowlist_refuses_a_drill_dispatch(self):
        for argv in (
            ("gh", "workflow", "run", "drill-full-rebuild.yml"),
            (
                "gh",
                "api",
                "--method",
                "POST",
                "repos/o/r/actions/workflows/d.yml/dispatches",
            ),
        ):
            self.assertFalse(allowlist.decide(list(argv)).allowed, argv)

    def test_allowlist_admits_check_and_fetch_forms(self):
        script = str(SCRIPT)
        self.assertTrue(
            allowlist.decide(["python3", script, "check", "p", "r"]).allowed
        )
        self.assertTrue(
            allowlist.decide(["python3", script, "fetch", "--allow-network"]).allowed
        )
        self.assertFalse(allowlist.decide(["python3", script, "fetch"]).allowed)


class EntrypointTests(unittest.TestCase):
    def test_script_runs_as_main(self):
        with (
            unittest.mock.patch.object(sys, "argv", ["drill_evidence.py", "--help"]),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as caught,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(caught.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
