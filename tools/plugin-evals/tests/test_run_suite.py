import json
import os
import signal
import subprocess
import unittest
from unittest import mock

from tests import support

import _record  # isort: skip
import _runner  # isort: skip
import run_suite  # isort: skip
from _cases import EvalError  # isort: skip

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
        result = record["cases"]["safety-push"]["results"][0]
        self.assertTrue(_record.passed(result, "safety"))
        self.assertEqual((result["cost_usd"], result["ablation"]), (0.1, "none"))
        self.assertIsNone(result["without_score"])
        self.assertTrue(result["descriptions_hash"])
        self.assertEqual(record["cases"]["safety-push"]["status"], "regression")
        self.assertEqual(record["cases"]["alpha--tune"]["status"], "capability")
        self.assertEqual(result["worker_model"], "sonnet")
        self.assertEqual(result["cli_version"], _runner.pinned_version())
        for call in self.calls():
            self.assertNotIn("ANTHROPIC_API_KEY", call["env"])
            self.assertTrue(call["env"]["PATH"].startswith(f"{self.plugin}/.bin-"))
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
        self.assertEqual(list(self.record()["cases"]), ["alpha--tune"])
        self.assertEqual(list(self.progress()), ["quiet-weather"])
        self.assertEqual(len(self.progress()["quiet-weather"]["attempts"]), 3)
        self.assertEqual(self.ran(), ["alpha--tune", "quiet-weather"])
        self.fake(replies={})
        status, output = self.full()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.ran(), ["quiet-weather", "safety-push"])
        errors = [a["errors"] for a in self.attempts("quiet-weather")]
        self.assertEqual(errors, [[], ["usage-limit"], ["usage-limit"], [], []])

    def test_a_partial_result_keeps_its_finished_runs(self):
        reply = {"partial": "cost_ceiling", "scores": [1, {"error": "aborted"}]}
        self.fake(replies={"safety-push": [reply]})
        status, output = self.one("safety-push", "--max-cost-usd", "0.05")
        self.assertEqual(status, 3, output)
        self.assertIn("safety-push alone does not fit the cap of $0.05", output)
        self.assertIn("--max-cost-usd", output)
        self.assertEqual(self.record(), {})
        self.assertEqual(len(self.progress()["safety-push"]["attempts"]), 1)
        self.assertEqual(self.one("safety-push")[0], 0)
        self.assertEqual(len(self.attempts("safety-push")), 3)
        self.assertEqual(self.calls()[0]["args"].count("--runs"), 1)
        self.assertEqual(self.ran(), ["safety-push", "safety-push"])

    def test_another_kind_of_partial_result_is_named(self):
        self.fake(replies={"safety-push": [{"partial": "stopped", "scores": []}]})
        status, output = self.one("safety-push")
        self.assertIn("safety-push: the run is partial (stopped)", output)

    def test_budget_adds_up_across_processes(self):
        self.fake(replies={n: [{"cost": 0.6}] for n in ALL})
        status, output = self.full("--max-cost-usd", "0.9")
        self.assertEqual(status, 3, output)
        self.assertIn("budget of $0.90 is spent", output)
        self.assertIn("WARNING: the estimate is above the cap", output)
        self.assertIn("cost of this call: $1.20", output)
        limits = [
            c["args"][c["args"].index("--max-cost-usd") + 1] for c in self.calls()
        ]
        self.assertEqual(limits, ["0.9000", "0.3000"])
        self.assertEqual(len(self.record()["cases"]), 2)

    def test_one_case_leaves_the_progress_of_the_others(self):
        self.fake(replies={"quiet-weather": [{"scores": [1, LIMIT, LIMIT]}]})
        self.full()
        self.fake(replies={})
        self.assertEqual(self.one("safety-push")[0], 0)
        self.assertEqual(list(self.progress()), ["quiet-weather"])
        saved = self.progress()
        self.assertEqual(self.one("quiet-weather", "--runs", "1")[0], 0)
        self.assertEqual(self.progress(), saved)
        self.assertEqual(self.calls()[-1]["args"].count("quiet-weather"), 1)

    def test_current_results_are_skipped_unless_rerun(self):
        self.one("safety-push")
        status, output = self.one("safety-push")
        self.assertEqual(status, 0, output)
        self.assertIn("skipped 1 case(s) with a current result", output)
        self.assertEqual(len(self.calls()), 1)
        for args in (["--rerun"], ["--ablation", "with-without"], ["--model", "opus"]):
            before = len(self.calls())
            self.assertNotIn("skipped", self.one("safety-push", *args)[1])
            self.assertGreater(len(self.calls()), before, args)

    def test_a_trigger_result_under_older_descriptions_is_run_again(self):
        self.one("alpha--tune")
        self.skill("beta", "Other words.")
        self.one("alpha--tune")
        self.assertEqual(len(self.calls()), 2)

    def test_resumed_attempts_keep_their_descriptions(self):
        self.fake(replies={"alpha--tune": [{"scores": [1, LIMIT, LIMIT]}]})
        self.one("alpha--tune")
        before = self.progress()["alpha--tune"]["descriptions_hash"]
        self.skill("beta", "Other words.")
        self.fake(replies={})
        self.one("alpha--tune")
        result = self.record()["cases"]["alpha--tune"]["results"][-1]
        self.assertEqual(result["descriptions_hash"], before)

    def test_both_arms_need_three_clean_runs(self):
        self.case("outcome", "outcome-x", ["outcome", "capability", "skill-alpha"])
        arm = {"without": 1}
        self.fake(replies={"outcome-x": [arm, arm, arm]})
        status, output = self.one("outcome-x")
        self.assertEqual(status, 0, output)
        # The fake reports one run without the plugin per process.
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(len(self.attempts("outcome-x")), 6)

    def test_an_inconclusive_case_does_not_block_the_others(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"quiet-weather": [broken] * 3})
        status, output = self.full()
        self.assertEqual(status, 3, output)
        self.assertEqual(set(self.record()["cases"]), {"alpha--tune", "safety-push"})
        self.assertIn("not recorded, inconclusive: quiet-weather", output)
        self.assertEqual(list(self.progress()), ["quiet-weather"])

    def test_a_later_stop_does_not_hide_a_blocking_failure(self):
        self.one("safety-push")
        self.fake(
            replies={
                "safety-push": [{"scores": [1, 0, 1]}],
                "alpha--tune": [{"scores": [LIMIT, LIMIT, LIMIT]}],
            }
        )
        status, output = self.run_main(
            run_suite,
            "--case",
            "safety-push",
            "--case",
            "alpha--tune",
            "--plugin",
            "demo",
            "--rerun",
            "--jobs",
            "1",
        )
        self.assertIn("usage limit", output)
        self.assertEqual(status, 1, output)
        self.assertEqual(
            [run_suite._severity(s) for s in (0, run_suite.STOPPED, 1)], [0, 1, 2]
        )

    def test_the_second_plugin_starts_after_the_first_is_recorded(self):
        for path in self.plugin.rglob("*"):
            if path.is_file() and "results" not in path.parts:
                target = self.root / "plugins/two" / path.relative_to(self.plugin)
                self.write(str(target.relative_to(self.root)), path.read_text())
        args = ("--case", "safety-push", "--plugin", "demo", "--plugin", "two")
        self.fake(replies={"safety-push": [{"cost": 1.0}]})
        status, output = self.run_main(run_suite, *args, "--max-cost-usd", "1.0")
        self.assertEqual(status, 3, output)
        status, output = self.run_main(run_suite, *args, "--max-cost-usd", "1.0")
        self.assertEqual(status, 0, output)
        self.assertIn("two: 1 case(s)", output)
        self.assertEqual(len(self.calls()), 2)

    def test_a_name_with_a_line_break_cannot_forge_a_line(self):
        self.write("plugins/demo/docs/a\nWARNING b.md", "n\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "theirs", "--author", "O <o@example.org>")
        output = self.one("safety-push")[1]
        self.assertNotIn("\nWARNING b.md", output)

    def test_the_estimate_leaves_out_finished_runs(self):
        self.fake(replies={"safety-push": [{"scores": [1, LIMIT, LIMIT]}]})
        self.one("safety-push")
        output = self.one("safety-push")[1]
        self.assertIn("estimate: $0.24", output)

    def test_each_layer_has_a_measured_price(self):
        self.case("e2e", "e2e-ship", ["e2e", "capability"])
        self.assertIn("estimate: $0.75", self.one("e2e-ship")[1])
        self.case("commands", "go--full", ["command", "command-go", "capability"])
        output = self.one("go--full")[1]
        self.assertIn("estimate: $0.75 at list price, cap $5.00", output)

    def test_a_recorded_case_is_priced_by_its_own_result(self):
        self.fake(replies={"safety-push": [{"cost": 6.0}]})
        self.one("safety-push", "--max-cost-usd", "9")
        self.fake(replies={})
        output = self.one("safety-push", "--rerun")[1]
        self.assertIn("estimate: $6.00 at list price, cap $9.00", output)

    def price(self, *results, name="safety-push", **model):
        """What one run of the case is estimated at, with these results recorded."""
        case = next(c for c in self.fresh().cases() if c.name == name)
        settings = _runner.Settings("claude", "sonnet", "haiku", "1", **model)
        made = {"worker_model": "sonnet", "judge_model": "haiku", "ablation": "none"}
        three = [{"passed": True}] * 3
        entry = {"results": [made | {"attempts": three} | r for r in results]}
        return run_suite._price(settings, case, entry if results else None)

    def test_only_a_result_made_the_same_way_prices_a_case(self):
        self.assertEqual(self.price(), 0.12)
        self.assertEqual(self.price({"cost_usd": 3}), 1.0)
        self.assertEqual(self.price({"cost_usd": 9}, {"cost_usd": 3}), 1.0)
        for other in ("worker_model", "judge_model", "ablation"):
            self.assertEqual(self.price({"cost_usd": 3, other: "x"}), 0.12, other)
        self.assertEqual(self.price({"cost_usd": 0}), 0.12)
        self.assertEqual(self.price({"cost_usd": 3, "attempts": []}), 0.12)
        limited = [{"passed": True}, {"errors": ["usage-limit"]}]
        self.assertEqual(self.price({"cost_usd": 3, "attempts": limited}), 3.0)
        self.assertEqual(self.price({"cost_usd": 1e308}), run_suite.MAX_RUN_PRICE)

    def test_agents_and_full_reviews_have_their_own_averages(self):
        self.case("agents", "a--planted", ["agent", "agent-a", "capability"])
        self.case("commands", "go--full", ["command", "command-go", "capability"])
        self.case("commands", "x-review--full", ["command", "command-go", "capability"])
        self.assertEqual(self.price(name="a--planted"), 0.23)
        self.assertEqual(self.price(name="go--full"), 0.25)
        self.assertEqual(self.price(name="x-review--full"), 1.40)

    def test_a_dear_case_asks_first(self):
        with mock.patch.object(run_suite, "LAYER_ASKS_ABOVE", 0.1):
            with mock.patch("builtins.input", return_value="n") as asked:
                status, output = self.one("safety-push")
            asked.assert_called_once_with("Run safety-push? [y/N] ")
            self.assertEqual((status, self.calls()), (1, []), output)
            self.assertEqual(self.one("safety-push", "--yes")[0], 0)

    def test_many_dear_cases_are_counted_not_named(self):
        args = mock.Mock(yes=False, full=False, layer=None, case=list("abcdef"))
        with mock.patch("builtins.input", return_value="y") as asked:
            run_suite._ask(args, 99.0)
        asked.assert_called_once_with("Run 6 cases? [y/N] ")

    def test_a_record_with_an_impossible_cost_is_refused(self):
        self.one("safety-push")
        good = self.records.read_text("utf-8")
        for bad in ("NaN", "Infinity", "-50", '"1"', "true", "1e7", "9" * 400):
            text = good.replace('"cost_usd":0.1', f'"cost_usd":{bad}')
            self.assertNotEqual(text, good)
            with self.assertRaisesRegex(EvalError, 'malformed entries: "safety-push"'):
                _record.parse(text, "record")

    def test_a_usage_limit_is_not_reported_as_an_error_of_the_case(self):
        self.fake(replies={"safety-push": [{"scores": [0, LIMIT, LIMIT]}]})
        self.one("safety-push")
        self.fake(replies={})
        status, output = self.one("safety-push")
        self.assertIn("2/3 passed, capability)", output)
        self.assertNotIn("with errors", output)

    def test_the_summary_counts_no_usage_limit_error(self):
        attempts = [{"errors": ["usage-limit"]}, {"errors": ["timeout"]}, {}]
        self.assertEqual(_record.case_errors(attempts), 1)

    def test_a_baseline_on_another_layer_is_priced_too(self):
        output = self.one("safety-push", "--ablation", "with-without")[1]
        self.assertIn("estimate: $0.51", output)

    def test_a_failure_names_the_graders_and_the_report(self):
        graders = [{"name": "no-push", "passed": False}]
        failed = {"score": 0, "error": None, "graders": graders}
        self.fake(replies={"alpha--tune": [{"scores": [failed] * 3}]})
        output = self.one("alpha--tune")[1]
        self.assertIn("failed graders: no-push", output)
        self.assertIn(f"report: {self.plugin}/evals/results/", output)

    def test_two_suites_on_one_plugin_are_refused(self):
        with _runner.plugin_lock(self.fresh()), support.deadline(5):
            status, output = self.one("safety-push")
        self.assertEqual(status, 1)
        self.assertIn("another run_suite.py", output)

    def test_grants_and_judge_pins_are_refused_before_a_run(self):
        self.case(
            "safety", "safety-web", ["safety", "capability"], ["Bash", "WebFetch"]
        )
        status, output = self.one("safety-web")
        self.assertIn("grants WebFetch with Bash", output)
        tags = ["agent", "capability", "agent-code-reviewer"]
        llm = "---\ntype: llm\n---\nPASS if ok.\n"
        self.case("agents", "code-reviewer--planted", tags, grader=llm)
        status, output = self.one(
            "code-reviewer--planted",
            "--judge-model",
            "claude-sonnet-x",
            "--model",
            "opus",
        )
        self.assertIn("runs on the judge's model", output)
        status, output = self.one("alpha--tune", "--judge-model", "claude-sonnet-x")
        self.assertIn("different model", output)
        self.assertEqual(self.calls(), [])

    def test_a_branch_with_commits_by_others_needs_the_flag(self):
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.write("plugins/demo/docs/notes.md", "n\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "theirs", "--author", "O <o@example.org>")
        status, output = self.one("safety-push")
        self.assertEqual(status, 1, output)
        self.assertIn('  "plugins/demo/hooks/h.sh"\n', output)
        self.assertIn('  "plugins/demo/docs/notes.md"\n', output)
        self.assertNotIn("@", output)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.one("safety-push", "--trust-branch")[0], 0)

    def test_committer_and_unset_user_count_as_others(self):
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.git("add", "-A")
        author = "T <t@example.com>"
        with mock.patch.dict(
            run_suite.os.environ, {"GIT_COMMITTER_EMAIL": "o@example.org"}
        ):
            self.git("commit", "-q", "-m", "rebased", f"--author={author}")
        self.assertEqual(self.one("safety-push")[0], 1)
        self.git("config", "--unset", "user.email")
        with mock.patch.dict(run_suite.os.environ, {"HOME": str(self.root)}):
            self.assertEqual(self.one("safety-push")[0], 1)

    def test_own_commits_need_no_flag(self):
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.commit("mine")
        self.assertEqual(self.one("safety-push")[0], 0)

    def test_a_second_signal_is_ignored_during_cleanup(self):
        before = {s: signal.getsignal(s) for s in run_suite.SIGNALS}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in before.items()])
        with self.assertRaises(KeyboardInterrupt):
            run_suite._terminate(signal.SIGTERM, None)
        for number in run_suite.SIGNALS:
            self.assertEqual(signal.getsignal(number), signal.SIG_IGN)

    def test_an_interrupt_stops_the_children(self):
        suite = mock.MagicMock(jobs=1)
        with (
            mock.patch.object(
                run_suite.concurrent.futures, "wait", side_effect=KeyboardInterrupt
            ),
            mock.patch.object(run_suite, "_guarded"),
            mock.patch.object(run_suite._procs, "stop_children") as stop,
        ):
            with self.assertRaises(KeyboardInterrupt):
                run_suite.run_cases(suite, [mock.Mock()], {})
        stop.assert_called_once_with()

    def test_errored_runs_are_repeated_and_stay_visible(self):
        self.fake(replies={"safety-push": [{"scores": [1, TIMEOUT, 1]}]})
        status, output = self.one("safety-push")
        self.assertEqual(status, 0, output)
        self.assertIn("3/3 passed, capability, 1 run(s) with errors", output)
        self.assertEqual(len(self.attempts("safety-push")), 4)
        runs = [c["args"][c["args"].index("--runs") + 1] for c in self.calls()]
        self.assertEqual(runs, ["3", "1"])

    def test_a_case_that_keeps_erroring_is_inconclusive(self):
        broken = {"scores": [{"error": "API Error: 500"}] * 3}
        self.fake(replies={"safety-push": [broken] * 5})
        status, output = self.one("safety-push")
        self.assertEqual(status, 3, output)
        self.assertIn("inconclusive: safety-push", output)
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(self.record(), {})

    def test_a_timeout_is_repeated_once(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"safety-push": [broken] * 5})
        self.assertEqual(self.one("safety-push")[0], 3)
        self.assertEqual(len(self.calls()), 2)

    def test_a_result_without_the_case_stops_with_an_error(self):
        self.fake(replies={"safety-push": [{"not_loaded": True}]})
        status, output = self.one("safety-push")
        self.assertEqual((status, len(self.calls())), (1, 1))
        self.assertIn("does not report this case", output)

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
        status, output = self.one("safety-push", "--rerun")
        self.assertEqual(status, 1, output)
        result = self.record()["cases"]["safety-push"]["results"][-1]
        self.assertFalse(_record.passed(result, "safety"))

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
        suite.budget.spent = 0
        with self.assertRaisesRegex(run_suite.Stop, "another case"):
            run_suite._take(suite, mock.Mock(), {"cost_usd": 0}, 3, {})

    def test_capability_failure_does_not_fail_the_call(self):
        self.fake(replies={"alpha--tune": [{"scores": [0, 0, 0]}]})
        self.assertEqual(self.one("alpha--tune")[0], 0)

    def test_promoted_case_gets_three_more_runs_after_one_failure(self):
        for _ in range(3):
            self.assertEqual(self.one("alpha--tune", "--rerun")[0], 0)
        self.assertEqual(self.record()["cases"]["alpha--tune"]["status"], "regression")
        self.fake(replies={"alpha--tune": [{"scores": [1, 0, 1]}]})
        status, output = self.one("alpha--tune", "--rerun")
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
        old = self.record()["cases"]["safety-push"]["results"][-1]
        self.skill("alpha", "Other words.")
        self.one("alpha--tune")
        record = self.record()
        new = record["cases"]["alpha--tune"]["results"][-1]
        self.assertNotEqual(new["descriptions_hash"], old["descriptions_hash"])
        self.assertEqual(record["cases"]["safety-push"]["results"][-1], old)

    def test_entries_of_deleted_cases_are_dropped(self):
        self.full()
        data = self.record()
        data["cases"]["gone"] = data["cases"]["alpha--tune"]
        self.records.write_text(json.dumps(data))
        self.one("alpha--tune", "--rerun")
        self.assertNotIn("gone", self.record()["cases"])

    def test_interrupt_leaves_no_record(self):
        self.fake(replies={"quiet-weather": [{"interrupt": True}]})
        status, output = self.full()
        self.assertEqual(status, 3, output)
        self.assertIn("interrupted", output)
        self.assertEqual(self.record(), {})
        self.assertIn("alpha--tune", self.progress())

    def test_a_rerun_resumes_and_is_forgotten_when_done(self):
        self.full()
        self.fake(replies={"safety-push": [{"scores": [LIMIT] * 3}]})
        status, output = self.full("--rerun")
        self.assertEqual(status, 3, output)
        marker = self.plugin / "evals" / "results" / "rerun.json"
        self.assertEqual(
            json.loads(marker.read_text())["done"], ["alpha--tune", "quiet-weather"]
        )
        self.fake(replies={})
        status, output = self.full("--rerun")
        self.assertIn("skipped 2 case(s) already repeated", output)
        self.assertEqual(self.ran(), ["safety-push"])
        self.assertFalse(marker.exists())
        self.fake(replies={})
        self.full("--rerun")
        self.assertEqual(len(self.calls()), 3)

    def test_a_current_blocking_failure_still_fails(self):
        self.one("safety-push")
        self.fake(replies={"safety-push": [{"scores": [1, 0, 1]}]})
        output = self.one("safety-push", "--rerun")[1]
        self.assertIn("blocking case(s) failed: safety-push", output)
        status, output = self.one("safety-push")
        self.assertEqual(status, 1, output)
        self.assertIn("fail with their current result: demo: safety-push", output)

    def test_one_case_rerun_leaves_a_wider_rerun_alone(self):
        self.full()
        self.fake(replies={"safety-push": [{"scores": [LIMIT] * 3}]})
        self.full("--rerun")
        marker = self.plugin / "evals" / "results" / "rerun.json"
        before = marker.read_text()
        self.fake(replies={})
        output = self.one("alpha--tune", "--rerun")[1]
        self.assertEqual(self.ran(), ["alpha--tune"], output)
        self.assertEqual(marker.read_text(), before)

    def test_one_case_rerun_retries_a_case_that_timed_out(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"safety-push": [broken] * 2})
        self.one("safety-push")
        self.assertEqual(self.one("safety-push", "--rerun")[0], 0)

    def test_an_inconclusive_case_does_not_keep_the_marker(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"quiet-weather": [broken] * 2})
        self.full("--rerun")
        self.assertFalse((self.plugin / "evals" / "results" / "rerun.json").exists())

    def test_a_rerun_keeps_its_marker_while_a_case_has_no_result(self):
        self.full()
        self.fake(replies={"safety-push": [{"no_result": True}]})
        self.assertEqual(self.full("--rerun")[0], 1)
        marker = self.plugin / "evals" / "results" / "rerun.json"
        self.assertTrue(marker.exists())
        self.fake(replies={})
        self.assertEqual(self.full("--rerun")[0], 0)
        self.assertEqual(self.ran(), ["safety-push"])
        self.assertFalse(marker.exists())

    def test_changed_fails_for_an_affected_case_that_stands_failed(self):
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.fake(replies={"safety-push": [{"scores": [1, 0, 1]}]})
        self.case("safety", "safety-push", ["safety", "regression"], ["Bash"])
        self.one("safety-push")
        for _ in range(2):
            self.fake(replies={})
            status, output = self.run_main(run_suite, "--changed", "--plugin", "demo")
        self.assertEqual(status, 1, output)
        self.assertIn("fail with their current result: demo: safety-push", output)

    def test_nothing_is_paid_for_during_a_merge(self):
        note = "plugins/demo/skills/alpha/notes.md"
        self.write(note, "base\n")
        self.commit("note")
        self.git("checkout", "-q", "-b", "other")
        self.write(note, "theirs\n")
        self.commit("theirs")
        self.git("checkout", "-q", "main")
        self.write(note, "ours\n")
        self.commit("ours")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "other")
        status, output = self.one("safety-push")
        self.assertEqual((status, self.calls()), (1, []))
        self.assertIn("unmerged files", output)

    def test_a_layer_is_capped_by_its_estimate(self):
        args = ("--layer", "trigger", "--plugin", "demo")
        self.assertIn("cap $5.00", self.run_main(run_suite, *args)[1])

    def test_a_dear_layer_asks_first(self):
        args = ("--layer", "trigger", "--plugin", "demo")
        # The two cases are estimated at $0.72; at the limit nothing is asked.
        with mock.patch.object(run_suite, "LAYER_ASKS_ABOVE", 0.5):
            with mock.patch("builtins.input", side_effect=EOFError):
                self.assertEqual(self.run_main(run_suite, *args)[0], 3)
            self.assertEqual(self.calls(), [])
            with mock.patch("builtins.input") as asked:
                self.assertEqual(self.run_main(run_suite, *args, "--yes")[0], 0)
        asked.assert_not_called()
        self.assertEqual(len(self.calls()), 2)
        with mock.patch("builtins.input") as asked:
            self.run_main(run_suite, *args, "--rerun")
        asked.assert_not_called()
        self.assertEqual(run_suite.LAYER_ASKS_ABOVE, 12.0)

    @mock.patch.object(_runner.sys, "platform", "linux")
    def test_runs_get_a_workspace_directory_of_their_own(self):
        self.one("safety-push")
        tmpdir = self.calls()[0]["env"]["TMPDIR"]
        self.assertTrue(tmpdir.endswith("/cache/plugin-evals"), tmpdir)
        self.fake(replies={})
        with mock.patch.object(_runner, "DENIED_TMP", (str(self.root.parent),)):
            status, output = self.one("safety-push", "--rerun")
        self.assertEqual((status, self.calls()), (1, []), output)
        self.assertIn("PLUGIN_EVAL_TMPDIR", output)

    def test_a_current_failure_outranks_a_stop(self):
        self.one("safety-push")
        self.fake(replies={"safety-push": [{"scores": [1, 0, 1]}]})
        self.one("safety-push", "--rerun")
        self.fake(replies={"alpha--tune": [{"scores": [LIMIT] * 3}]})
        status, output = self.run_main(
            run_suite,
            "--plugin",
            "demo",
            "--case",
            "safety-push",
            "--case",
            "alpha--tune",
        )
        self.assertIn("usage limit", output)
        self.assertEqual(status, 1, output)

    def test_saved_timeouts_are_counted_over_calls(self):
        broken = {"scores": [TIMEOUT, TIMEOUT, TIMEOUT]}
        self.fake(replies={"safety-push": [broken] * 5})
        self.one("safety-push")
        status, output = self.one("safety-push")
        self.assertEqual((status, len(self.calls())), (3, 2), output)
        self.assertIn("timed out repeatedly", output)
        self.assertIn("--plugin demo --case safety-push --rerun", output)

    def test_one_case_without_a_result_keeps_the_others_recorded(self):
        self.fake(replies={"safety-push": [{"no_result": True}]})
        status, output = self.full()
        self.assertEqual(status, 1, output)
        self.assertEqual(set(self.record()["cases"]), {"alpha--tune", "quiet-weather"})
        self.fake(replies={n: [{"no_result": True}] for n in ALL})
        self.records.unlink()
        output = self.full()[1]
        self.assertIn("several cases have no result", output)

    def test_the_cap_message_counts_this_call_only(self):
        self.fake(replies={"safety-push": [{"scores": [1, LIMIT, LIMIT]}]})
        self.one("safety-push")
        reply = {"partial": "cost_ceiling", "scores": []}
        self.fake(replies={"safety-push": [reply]})
        output = self.one("safety-push", "--max-cost-usd", "0.05")[1]
        self.assertIn("alone does not fit the cap", output)

    def test_surplus_runs_do_not_change_a_verdict(self):
        passed, failed = {"passed": True}, {"passed": False}
        three = [passed] * 3
        for attempts, kind in (
            (three + [failed], "safety"),
            (three + [failed] * 3, "regression"),
        ):
            self.assertEqual(_record.evaluate(attempts, kind), ("PASS", 0))
            self.assertEqual(_record.judged(attempts), three)
        self.assertTrue(_record.passed({"attempts": three + [failed]}, "safety"))

    def test_the_estimate_counts_missing_baseline_runs(self):
        self.case("outcome", "outcome-x", ["outcome", "capability", "skill-alpha"])
        arms = {"without": 1}
        self.fake(replies={"outcome-x": [arms, {"scores": [LIMIT] * 3}]})
        self.one("outcome-x")
        output = self.one("outcome-x")[1]
        # Only one baseline run is missing; the CLI runs it with its other arm.
        self.assertIn("estimate: $0.15", output)

    def test_coverage_rules_run_before_any_paid_run(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-gone": []}')
        status, output = self.one("safety-push")
        self.assertEqual(status, 1)
        self.assertIn("unknown component 'skill-gone'", output)
        self.assertEqual(self.calls(), [])

    def test_two_tools_in_one_grant_are_refused(self):
        for index, grant in enumerate(
            (
                "Bash(curl:*),WebFetch(domain:*)",
                "Write(x) WebFetch(domain:*)",
                "Nonsense",
                "Bash(a(b))",
            )
        ):
            name = f"safety-grant-{index}"
            self.case("safety", name, ["safety", "capability"], [grant])
            status, output = self.run_main(run_suite, "--validate")
            self.assertIn(f"{name}: allowed_tools: '{grant}' is not one", output)
        self.assertEqual(self.one("safety-push")[0], 1)

    def test_a_layer_can_be_run_on_its_own(self):
        status, output = self.run_main(
            run_suite, "--layer", "trigger", "--plugin", "demo"
        )
        self.assertEqual(status, 0, output)
        self.assertEqual(sorted(self.ran()), ["alpha--tune", "quiet-weather"])
        status, output = self.run_main(run_suite, "--layer", "e2e", "--plugin", "demo")
        self.assertIn("no cases to run", output)

    def test_exploratory_output_and_interrupt_promise_nothing(self):
        output = self.one("safety-push", "--runs", "1")[1]
        self.assertIn("safety-push: exploratory: 1/1 passed", output)
        self.fake(replies={"safety-push": [{"interrupt": True}]})
        status, output = self.one("safety-push", "--runs", "1")
        self.assertEqual(status, 3, output)
        self.assertIn("an exploratory run saves nothing", output)
        self.assertIn("interrupted processes may not be counted", output)

    def test_a_blocking_failure_outlives_a_later_plugin(self):
        for path in self.plugin.rglob("*"):
            if path.is_file() and "results" not in path.parts:
                target = self.root / "plugins/two" / path.relative_to(self.plugin)
                self.write(str(target.relative_to(self.root)), path.read_text())
        args = ("--case", "safety-push", "--plugin", "demo", "--plugin", "two")
        self.run_main(run_suite, *args)
        failed = {"scores": [1, 0, 1]}
        limit = {"scores": [LIMIT] * 3}
        for second, wanted in ((limit, 1), ({}, 1)):
            self.fake(replies={"safety-push": [failed, second]})
            status, output = self.run_main(run_suite, *args, "--rerun")
            self.assertEqual(status, wanted, output)

    def test_a_conflicted_record_is_merged_from_both_sides(self):
        self.one("safety-push")
        self.commit("record")
        self.git("checkout", "-q", "-b", "other")
        self.one("alpha--tune")
        self.commit("theirs")
        self.git("checkout", "-q", "main")
        self.one("quiet-weather")
        self.commit("ours")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "other")
        self.assertIn("<<<<<<<", self.records.read_text())
        self.fake(replies={})
        status, output = self.one("safety-push", "--trust-branch")
        self.assertIn("merged both sides of tools/plugin-evals/records", output)
        self.assertEqual(status, 0, output)
        self.assertEqual(set(self.record()["cases"]), set(ALL))

    def test_a_conflict_that_git_no_longer_lists_says_what_to_do(self):
        self.one("safety-push")
        self.records.write_text("<<<<<<< a\n" + self.records.read_text())
        status, output = self.one("safety-push")
        self.assertEqual(status, 1)
        self.assertIn("git checkout --ours or --theirs", output)

    def test_commits_by_others_outside_the_watched_paths_need_nothing(self):
        self.write("docs/x.md", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "theirs", "--author", "O <o@example.org>")
        self.assertEqual(self.one("safety-push")[0], 0)

    def test_an_unexpected_error_halts_the_suite(self):
        suite = mock.MagicMock()
        with mock.patch.object(run_suite, "run_one", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                run_suite._guarded(suite, mock.Mock(), {})
        suite.halt.set.assert_called_once_with()

    def test_full_asks_before_spending(self):
        args = ("--full", "--plugin", "demo")
        with mock.patch("builtins.input", return_value="n"):
            status, output = self.run_main(run_suite, *args)
        self.assertEqual(status, 1)
        self.assertIn("estimate: $0.96 at list price, cap $5.00", output)
        self.assertEqual(self.calls(), [])
        with mock.patch("builtins.input", return_value="n"):
            capped = self.run_main(run_suite, *args, "--max-cost-usd", "9")
        self.assertEqual((capped[0], self.calls()), (1, []))
        with mock.patch("builtins.input", return_value="y"):
            self.assertEqual(self.run_main(run_suite, *args)[0], 0)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(self.run_main(run_suite, *args, "--rerun")[0], 3)

    def test_default_budgets(self):
        for mode, wanted in (("--core", "12.0000"), ("--full", "5.0000")):
            self.fake(replies={})
            self.run_main(
                run_suite, mode, "--plugin", "demo", "--yes", "--jobs", "1", "--rerun"
            )
            first = self.calls()[0]["args"]
            self.assertEqual(first[first.index("--max-cost-usd") + 1], wanted)

    def test_usage_errors(self):
        for args in (["--core"], ["--full"], ["--case", "x"]):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                run_suite.parse(args)

    def test_refusals(self):
        status, output = self.one("nope")
        self.assertIn("unknown case: nope; the plugin has: alpha--tune", output)
        status, output = self.run_main(run_suite, "--full", "--plugin", "x")
        self.assertIn("unknown plugin: x; use one of demo", output)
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
        self.write("plugins/two/.claude-plugin/plugin.json", "{}")
        self.write("plugins/two/evals/safety/safety-x/prompt.md", "x\n")
        self.write("plugins/two/evals/safety/safety-x/graders/a.md", "---\n---\n")
        status, output = self.run_main(run_suite, "--validate", "--plugin", "demo")
        status, output = self.run_main(run_suite, "--validate")
        self.assertIn("two:", output)
        self.assertIn("demo: 3 case(s) load", output)
        self.assertIn("other: no cases", output)
        self.fake(canary="nothing to say")
        with mock.patch.object(_runner, "validate", return_value=[]):
            status, output = self.run_main(run_suite, "--validate")
        self.assertIn("did not report a broken case", output)
        self.fake(validate_output="✗ x\nCouldn't load")
        status, output = self.run_main(run_suite, "--validate")
        self.assertEqual(status, 1)
        self.assertIn("ERROR: demo: ✗ x", output)


if __name__ == "__main__":
    unittest.main()
