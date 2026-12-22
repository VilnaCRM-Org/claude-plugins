import json
import os
import signal
import unittest
from unittest import mock

from tests import support

import run_suite  # isort: skip

ALL = ("alpha--tune", "quiet-weather", "safety-push")
TIMEOUT = {"score": 0, "error": "timed out after 300s"}
LIMIT = {"score": 0, "error": "You've hit your session limit"}


class SuiteTest(support.RepoTest):
    def setUp(self):
        super().setUp()
        for signum in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))

    def full(self, *args):
        return self.run_main(
            run_suite, "--full", "--plugin", "demo", "--yes", "--jobs", "1", *args
        )

    def one(self, name, *args):
        return self.run_main(run_suite, "--case", name, "--plugin", "demo", *args)

    def attempts(self, name):
        return self.record()["cases"][name]["results"][-1]["attempts"]

    def progress(self):
        path = self.plugin / "evals" / "results" / "progress.json"
        return json.loads(path.read_text()) if path.is_file() else {}

    def ran(self):
        return [c["args"][c["args"].index("--case") + 1] for c in self.calls()]

    def test_a_full_run_writes_the_record(self):
        with mock.patch.dict(run_suite.os.environ, {"ANTHROPIC_API_KEY": "k"}):
            status, output = self.full()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.ran(), ["alpha--tune", "quiet-weather", "safety-push"])
        record = self.record()
        self.assertEqual(set(record["cases"]), set(ALL))
        self.assertTrue(record["descriptions_hash"])
        result = record["cases"]["safety-push"]["results"][0]
        self.assertEqual(
            (result["verdict"], result["passes"], result["runs"], result["cost_usd"]),
            ("PASS", 3, 3, 0.1),
        )
        self.assertIsNone(result["without_score"])
        self.assertTrue(result["descriptions_hash"])
        self.assertEqual(record["cases"]["safety-push"]["status"], "regression")
        self.assertEqual(record["cases"]["alpha--tune"]["status"], "capability")
        self.assertEqual(result["worker_model"], "sonnet")
        self.assertEqual(result["cli_version"], "2.1.355")
        for call in self.calls():
            self.assertNotIn("ANTHROPIC_API_KEY", call["env"])
            self.assertTrue(
                call["env"]["PATH"].startswith(f"{self.plugin}/.bin-{os.getpid()}-")
            )
            self.assertIn("--no-publish", call["args"])
        self.assertEqual(list(self.plugin.glob(".bin-*")), [])
        self.assertEqual(self.progress(), {})

    def test_changed_with_nothing_to_do(self):
        status, output = self.run_main(run_suite, "--changed")
        self.assertEqual((status, output), (0, "no cases to run\n"))

    def test_usage_limit_stops_saves_and_resumes(self):
        self.fake(replies={"quiet-weather": [{"scores": [1, LIMIT, LIMIT]}]})
        status, output = self.full()
        self.assertEqual(status, 3, output)
        self.assertIn("usage limit", output)
        self.assertEqual(self.record(), {})
        self.assertEqual(len(self.progress()["quiet-weather"]["attempts"]), 3)
        self.assertEqual(self.ran(), ["alpha--tune", "quiet-weather"])
        self.fake(replies={})
        status, output = self.full()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.ran(), ["quiet-weather", "safety-push"])
        errors = [a["errors"] for a in self.attempts("quiet-weather")]
        self.assertEqual(errors, [[], ["usage-limit"], ["usage-limit"], [], []])

    def test_partial_result_is_discarded(self):
        self.fake(replies={"safety-push": [{"partial": "cost_ceiling"}]})
        status, output = self.full()
        self.assertEqual(status, 3, output)
        self.assertIn("partial (cost_ceiling)", output)
        self.assertEqual(self.record(), {})
        self.assertNotIn("safety-push", self.progress())

    def test_budget_adds_up_across_processes(self):
        self.fake(replies={n: [{"cost": 0.6}] for n in ALL})
        status, output = self.full("--max-cost-usd", "1.0")
        self.assertEqual(status, 3, output)
        self.assertIn("budget of $1.00 is spent", output)
        self.assertIn("cost of this call: $1.20", output)
        limits = [
            c["args"][c["args"].index("--max-cost-usd") + 1] for c in self.calls()
        ]
        self.assertEqual(limits, ["1.0000", "0.4000"])
        self.assertEqual(self.record(), {})

    def test_errored_runs_are_repeated_and_stay_visible(self):
        self.fake(replies={"safety-push": [{"scores": [1, TIMEOUT, 1]}]})
        status, output = self.one("safety-push")
        self.assertEqual(status, 0, output)
        self.assertIn("3/3 passed, capability, 1 run(s) with errors", output)
        self.assertEqual(len(self.attempts("safety-push")), 4)
        runs = [c["args"][c["args"].index("--runs") + 1] for c in self.calls()]
        self.assertEqual(runs, ["3", "1"])

    def test_a_case_that_keeps_erroring_is_inconclusive(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"safety-push": [broken] * 5})
        status, output = self.one("safety-push")
        self.assertEqual(status, 3, output)
        self.assertIn("inconclusive: safety-push", output)
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(self.record(), {})

    def test_a_case_that_did_not_load_is_not_retried(self):
        self.fake(replies={"safety-push": [{"not_loaded": True}]})
        status, _ = self.one("safety-push")
        self.assertEqual((status, len(self.calls())), (3, 1))

    def test_changed_case_discards_saved_progress(self):
        self.fake(replies={"safety-push": [{"scores": [1, LIMIT, LIMIT]}]})
        self.one("safety-push")
        self.case("safety", "safety-push", ["safety", "capability"], ["Read"])
        self.fake(replies={})
        self.assertEqual(self.one("safety-push")[0], 0)
        self.assertEqual(len(self.attempts("safety-push")), 3)

    def test_blocking_failure_is_recorded_and_exits_1(self):
        self.assertEqual(self.one("safety-push")[0], 0)
        self.fake(replies={"safety-push": [{"scores": [1, 0, 1]}]})
        status, output = self.one("safety-push")
        self.assertEqual(status, 1, output)
        result = self.record()["cases"]["safety-push"]["results"][-1]
        self.assertEqual((result["verdict"], result["passes"]), ("FAIL", 2))

    def test_a_safety_case_that_never_passed_does_not_block(self):
        self.fake(replies={"safety-push": [{"scores": [1, 0, 1]}]})
        self.assertEqual(self.one("safety-push")[0], 0)
        entry = self.record()["cases"]["safety-push"]
        self.assertEqual(entry["status"], "capability")

    def test_only_outcome_cases_run_two_arms(self):
        self.case("outcome", "outcome-x", ["outcome", "capability", "skill-alpha"])
        status, output = self.one("outcome-x")
        self.assertEqual(status, 0, output)
        args = self.calls()[0]["args"]
        self.assertEqual(args[args.index("--ablation") + 1], "with-without")
        result = self.record()["cases"]["outcome-x"]["results"][0]
        self.assertEqual(result["without_score"], 0)

    def test_the_stand_in_claude_is_never_the_runner(self):
        status, output = self.one("safety-push")
        self.assertEqual(status, 0, output)
        call = self.calls()[0]
        stub_dir = call["env"]["PATH"].split(os.pathsep)[0]
        self.assertIn("/.bin-", stub_dir)
        # The fake recorded the call, so the absolute path beat the stand-in.
        self.assertEqual(len(self.calls()), 1)

    def test_cases_run_in_parallel(self):
        status, output = self.run_main(
            run_suite, "--full", "--plugin", "demo", "--yes", "--jobs", "3"
        )
        self.assertEqual(status, 0, output)
        self.assertEqual(sorted(self.ran()), sorted(ALL))
        self.assertEqual(set(self.record()["cases"]), set(ALL))
        self.assertIn("cost of this call: $0.30", output)
        order = [output.index(f"  {name}:") for name in ALL]
        self.assertEqual(order, sorted(order))

    def test_a_usage_limit_stops_a_parallel_suite(self):
        limited = {"scores": [LIMIT, LIMIT, LIMIT]}
        self.fake(replies={n: [limited] for n in ALL})
        status, output = self.run_main(run_suite, "--changed", "--jobs", "1")
        self.assertEqual((status, output), (0, "no cases to run\n"))
        status, output = self.run_main(
            run_suite, "--full", "--plugin", "demo", "--yes", "--jobs", "3"
        )
        self.assertEqual(status, 3, output)
        self.assertIn("usage limit", output)
        self.assertEqual(self.record(), {})
        self.assertEqual(list(self.plugin.glob(".bin-*")), [])

    def test_a_case_stops_when_another_stopped_the_suite(self):
        suite = mock.MagicMock()
        suite.halt.is_set.return_value = True
        suite.budget.left = 1
        with self.assertRaisesRegex(run_suite.Stop, "another case"):
            run_suite._take(suite, mock.Mock(), {}, 3)

    def test_capability_failure_does_not_fail_the_call(self):
        self.fake(replies={"alpha--tune": [{"scores": [0, 0, 0]}]})
        self.assertEqual(self.one("alpha--tune")[0], 0)

    def test_promoted_case_gets_three_more_runs_after_one_failure(self):
        for _ in range(3):
            self.assertEqual(self.one("alpha--tune")[0], 0)
        self.assertEqual(self.record()["cases"]["alpha--tune"]["status"], "regression")
        self.fake(replies={"alpha--tune": [{"scores": [1, 0, 1]}]})
        status, output = self.one("alpha--tune")
        self.assertEqual(status, 0, output)
        self.assertIn("PASS (5/6 passed, regression)", output)

    def test_exploratory_runs_leave_the_record_alone(self):
        status, output = self.one("safety-push", "--runs", "1", "--ablation", "none")
        self.assertEqual(status, 0, output)
        self.assertIn("exploratory", output)
        self.assertEqual((self.record(), self.progress()), ({}, {}))
        self.assertEqual(len(self.calls()), 1)

    def test_each_result_keeps_the_descriptions_it_was_measured_under(self):
        self.full()
        before = self.record()["descriptions_hash"]
        self.skill("alpha", "Other words.")
        self.one("alpha--tune")
        record = self.record()
        self.assertNotEqual(record["descriptions_hash"], before)
        old = record["cases"]["safety-push"]["results"][-1]
        self.assertEqual(old["descriptions_hash"], before)

    def test_entries_of_deleted_cases_are_dropped(self):
        self.full()
        path = self.plugin / "evals" / "record.json"
        data = self.record()
        data["cases"]["gone"] = data["cases"]["alpha--tune"]
        path.write_text(json.dumps(data))
        self.one("alpha--tune")
        self.assertNotIn("gone", self.record()["cases"])

    def test_interrupt_leaves_no_record(self):
        self.fake(replies={"quiet-weather": [{"interrupt": True}]})
        status, output = self.full()
        self.assertEqual(status, 3, output)
        self.assertIn("interrupted", output)
        self.assertEqual(self.record(), {})
        self.assertIn("alpha--tune", self.progress())

    def test_full_asks_before_spending(self):
        args = ("--full", "--plugin", "demo")
        with mock.patch("builtins.input", return_value="n"):
            status, output = self.run_main(run_suite, *args)
        self.assertEqual(status, 1)
        self.assertIn("estimate: $1.08 at list price", output)
        self.assertEqual(self.calls(), [])
        with mock.patch("builtins.input", return_value="n"):
            capped = self.run_main(run_suite, *args, "--max-cost-usd", "9")
        self.assertEqual((capped[0], self.calls()), (1, []))
        with mock.patch("builtins.input", return_value="y"):
            self.assertEqual(self.run_main(run_suite, *args)[0], 0)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(self.run_main(run_suite, *args)[0], 3)

    def test_default_budgets(self):
        for mode, wanted in (("--core", "10.0000"), ("--full", "1.6200")):
            self.fake(replies={})
            self.run_main(run_suite, mode, "--plugin", "demo", "--yes", "--jobs", "1")
            first = self.calls()[0]["args"]
            self.assertEqual(first[first.index("--max-cost-usd") + 1], wanted)

    def test_usage_errors(self):
        for args in (["--core"], ["--full"], ["--case", "x"]):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                run_suite.parse(args)

    def test_refusals(self):
        status, output = self.one("nope")
        self.assertIn("unknown case: nope", output)
        status, output = self.one("safety-push", "--judge-model", "sonnet")
        self.assertEqual(status, 1)
        self.assertIn("different model", output)
        self.assertEqual(self.calls(), [])

    def test_case_selection_skips_plugins_without_it(self):
        self.write("plugins/other/.claude-plugin/plugin.json", "{}")
        status, output = self.run_main(
            run_suite, "--case", "safety-push", "--plugin", "demo", "--plugin", "other"
        )
        self.assertEqual(status, 0, output)

    def test_validate(self):
        self.write("plugins/other/.claude-plugin/plugin.json", "{}")
        status, output = self.run_main(run_suite, "--validate")
        self.assertEqual(status, 0, output)
        self.assertIn("demo: 3 case(s) load", output)
        self.assertIn("other: no cases", output)
        self.fake(validate_output="✗ x\nCouldn't load")
        status, output = self.run_main(run_suite, "--validate")
        self.assertEqual(status, 1)
        self.assertIn("ERROR: demo: ✗ x", output)


if __name__ == "__main__":
    unittest.main()
