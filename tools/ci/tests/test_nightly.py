"""The nightly workflow: its change gate and its failure issue, run with a stub gh."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
# Logs every call. The issue list and the last green run print what the case sets.
STUB = """#!/bin/sh
echo "$*" >> "$GH_LOG"
case "$*" in
  *state=open*) printf %s "$OPEN_ISSUE" ;;
  */runs?*) printf %s "$LAST_SHA" ;;
esac
"""


def read(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def run_step(job: str, **env) -> tuple[list[str], str]:
    """The gh calls and the step output of the only step of a nightly job."""
    script = read("nightly.yml")["jobs"][job]["steps"][0]["run"]
    with tempfile.TemporaryDirectory() as tmp:
        stub = Path(tmp) / "gh"
        stub.write_text(STUB)
        stub.chmod(0o755)
        log, output = Path(tmp) / "log", Path(tmp) / "output"
        log.touch()
        output.touch()
        env = {
            "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
            "GH_LOG": str(log),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_SERVER_URL": "https://example.test",
            "GITHUB_RUN_ID": "7",
            "GITHUB_SHA": "abc",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_REF_NAME": "main",
            "OPEN_ISSUE": "",
            "LAST_SHA": "",
        } | env
        subprocess.run(["bash", "-c", script], check=True, env=env, capture_output=True)
        return log.read_text().splitlines(), output.read_text().strip()


def writes(changed: str, bats: str, **env) -> list[str]:
    calls, _ = run_step("report", CHANGED_RESULT=changed, BATS_RESULT=bats, **env)
    return calls[1:]


class TestChangeGate(unittest.TestCase):
    def test_a_scheduled_run_needs_a_change_since_the_last_green_one(self):
        for last, expected in (
            ("abc", "run=false"),
            ("old", "run=true"),
            ("", "run=true"),
        ):
            with self.subTest(last=last):
                _, output = run_step(
                    "changed", GITHUB_EVENT_NAME="schedule", LAST_SHA=last
                )
                self.assertEqual(output, expected)

    def test_a_dispatch_always_runs(self):
        calls, output = run_step(
            "changed", GITHUB_EVENT_NAME="workflow_dispatch", LAST_SHA="abc"
        )
        self.assertEqual((calls, output), ([], "run=true"))


class TestFailureIssue(unittest.TestCase):
    def test_a_failure_opens_one_issue_with_the_run_link(self):
        for results in (("success", "failure"), ("failure", "skipped")):
            with self.subTest(results=results):
                [call, *_] = writes(*results)
                self.assertIn("api repos/o/r/issues -f title=", call)

    def test_a_second_failure_comments_on_the_open_issue(self):
        [call, *_] = writes("success", "failure", OPEN_ISSUE="5")
        self.assertIn("repos/o/r/issues/5/comments", call)

    def test_a_green_run_on_main_closes_the_open_issue(self):
        calls = writes("success", "success", OPEN_ISSUE="5")
        self.assertIn("api -X PATCH repos/o/r/issues/5 -f state=closed", calls)

    def test_nothing_is_written_otherwise(self):
        branch = {"GITHUB_REF": "refs/heads/x", "OPEN_ISSUE": "5"}
        self.assertEqual(writes("success", "success"), [])
        self.assertEqual(writes("success", "skipped", OPEN_ISSUE="5"), [])
        self.assertEqual(writes("success", "success", **branch), [])


class TestBatsRunsAtNight(unittest.TestCase):
    def test_bats_runs_only_for_the_nightly_call_and_release_tags(self):
        jobs = read("ci.yml")["jobs"]
        condition = jobs.pop("bats")["if"]
        self.assertEqual(condition, "${{ inputs.nightly || github.ref_type == 'tag' }}")
        for name, job in jobs.items():
            with self.subTest(job=name):
                self.assertEqual(job["if"], "${{ !inputs.nightly }}")
        nightly = read("nightly.yml")["jobs"]["nightly-bats"]
        self.assertEqual(nightly["uses"], "./.github/workflows/ci.yml")
        self.assertEqual(nightly["with"], {"nightly": True})


if __name__ == "__main__":
    unittest.main()
