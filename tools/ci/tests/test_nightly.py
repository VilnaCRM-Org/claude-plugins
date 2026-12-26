"""The nightly workflow: its change gate and its failure issue, run with a stub gh."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
RUN_URL = "https://example.test/o/r/actions/runs/7"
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
                self.assertIn(RUN_URL, call)

    def test_a_second_failure_comments_on_the_open_issue(self):
        [call, *_] = writes("success", "failure", OPEN_ISSUE="5")
        self.assertIn("repos/o/r/issues/5/comments", call)
        self.assertIn(RUN_URL, call)

    def test_a_green_run_on_main_closes_the_open_issue(self):
        calls = writes("success", "success", OPEN_ISSUE="5")
        self.assertIn("api -X PATCH repos/o/r/issues/5 -f state=closed", calls)

    def test_nothing_is_written_otherwise(self):
        branch = {"GITHUB_REF": "refs/heads/x", "OPEN_ISSUE": "5"}
        self.assertEqual(writes("success", "success"), [])
        self.assertEqual(writes("success", "skipped", OPEN_ISSUE="5"), [])
        self.assertEqual(writes("success", "success", **branch), [])


def triggers(workflow: dict) -> dict:
    return workflow[True]  # PyYAML reads the "on" key as a boolean


# Check names a branch rule requires, or may require, before and after #951.
REQUIRED = {
    "manifest-validate",
    "markdown-lint",
    "shellcheck",
    "bats",
    "frontmatter-check",
    "profile-keys-check",
    "generalization-audit",
    "prompt-lint",
    "lint-selftest",
    "static-checks",
    "prompt-lint-and-selftest",
    "Static detection (semgrep TP/TN)",
    "plugin-validate-cli",
    "prompt-judge",
    "Seed judge (LLM, skip-clean)",
    "Python checks",
    "Security-audit Python checks",
}
RELEASE_TAGS = [
    "php-backend-sdlc-v*",
    "react-frontend-sdlc-v*",
    "devops-sdlc-v*",
    "rust-backend-sdlc-v*",
]


class TestTriggersAndConcurrency(unittest.TestCase):
    def setUp(self):
        self.found = {p.name: read(p.name) for p in WORKFLOWS.glob("*.y*ml")}

    def test_the_trigger_set_has_no_push_to_main(self):
        expected = {name: {"pull_request"} for name in self.found}
        expected["ci.yml"] |= {"push", "workflow_call"}
        expected["devops-k8s-fixtures.yml"] |= {"workflow_dispatch"}
        expected["nightly.yml"] = {"schedule", "workflow_dispatch"}
        actual = {name: set(triggers(w)) for name, w in self.found.items()}
        self.assertEqual(actual, expected)
        self.assertEqual(triggers(self.found["ci.yml"])["push"], {"tags": RELEASE_TAGS})

    def test_only_replaced_pull_request_runs_are_cancelled(self):
        group = re.compile(
            r"\$\{\{ github\.workflow \}\}-(\$\{\{ github\.event_name \}\}-)?"
            r"\$\{\{ github\.event\.pull_request\.number \|\| github\.run_id \}\}"
        )
        for name, workflow in self.found.items():
            if "pull_request" not in triggers(workflow):
                continue
            with self.subTest(workflow=name):
                concurrency = workflow["concurrency"]
                self.assertRegex(concurrency["group"], group)
                self.assertEqual(
                    concurrency["cancel-in-progress"],
                    "${{ github.event_name == 'pull_request' }}",
                )

    def test_no_nightly_check_carries_a_required_name(self):
        def names(workflow):
            jobs = self.found[workflow]["jobs"]
            return {job.get("name", key) for key, job in jobs.items()}

        checks = names("nightly.yml")
        checks |= {f"nightly-bats / {name}" for name in names("ci.yml")}
        self.assertIn("nightly-bats", checks)
        self.assertEqual(checks & REQUIRED, set())

    def test_one_failure_report_runs_at_a_time(self):
        self.assertEqual(
            self.found["nightly.yml"]["jobs"]["report"]["concurrency"],
            {"group": "nightly-report", "cancel-in-progress": False},
        )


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
