import json
import shutil
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _record  # isort: skip
import check_record  # isort: skip


class CheckTest(support.RepoTest):
    def plugin_object(self):
        return _cases.load_plugins(self.root)[0]

    def accept(self, *names, passed=(True, True, True), model="m"):
        plugin = self.plugin_object()
        record = _record.load(plugin.record_path) or _record.empty_record()
        cases = {c.name: c for c in plugin.cases()}
        for name in names:
            _record.add_result(
                record,
                name,
                {
                    "hashes": _record.hashes(plugin, cases[name]),
                    "worker_model": model,
                    "judge_model": "j",
                    "cli_version": "1",
                    "attempts": [{"passed": p, "errors": []} for p in passed],
                    "descriptions_hash": _record.descriptions_hash(plugin),
                    "verdict": "PASS" if all(passed) else "FAIL",
                },
                "safety" in cases[name].tags,
            )
        _record.write(plugin.record_path, record)

    def land(self):
        self.commit("land")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def check(self):
        return self.run_main(check_record)

    def test_a_repository_without_cases_passes_without_git(self):
        for directory in (self.plugin / "evals").rglob("prompt.md"):
            directory.unlink()
        status, output = self.run_main(check_record, "--base", "nope")
        self.assertEqual((status, output), (0, "eval record: OK\n"))

    def test_unchanged_repository_without_a_record_passes(self):
        self.assertEqual(self.check()[0], 0)

    def test_current_record_passes(self):
        self.accept("alpha--tune", "quiet-weather", "safety-push")
        self.assertEqual(self.check(), (0, "eval record: OK\n"))

    def test_stale_entry_fails_only_when_this_change_caused_it(self):
        self.accept("alpha--tune")
        self.write("plugins/demo/skills/alpha/SKILL.md", "---\n---\nnew\n")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("alpha--tune: stale result", output)
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("WARNING: demo: alpha--tune: stale result", output)

    def test_blocking_case_must_pass(self):
        self.accept("safety-push")
        self.accept("safety-push", passed=(True, False, True))
        self.accept("alpha--tune", passed=(False, False, False))
        self.land()
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("safety-push: blocking safety case is FAIL", output)
        self.assertNotIn("alpha--tune", output)

    def test_a_verdict_is_recomputed_from_the_attempts(self):
        self.accept("alpha--tune", passed=(True,))
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("without a conclusive result", output)

    def test_missing_entry_fails_only_in_a_complete_layer(self):
        self.accept("quiet-weather")
        self.land()
        self.skill("alpha", "Do alpha.", "color: red\n")
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("alpha--tune: changed, but has no result", output)
        for name in ("alpha--heldout", "beta--tune", "beta--heldout"):
            skill = name.split("--")[0]
            tags = ["trigger", "capability", f"skill-{skill}"]
            self.case("trigger", name, tags)
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("ERROR: demo: alpha--tune: changed, but has no result", output)
        self.assertTrue(output.endswith("run_suite.py --changed\n"), output)

    def test_warnings(self):
        self.accept("alpha--tune")
        path = self.records
        data = self.record()
        data["cases"]["gone"] = data["cases"]["alpha--tune"]
        path.write_text(json.dumps(data))
        self.skill("beta", "Other words.")
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("gone: recorded, but no such case", output)
        self.assertIn("(1 trigger result(s) under older descriptions", output)

    def baseline(self):
        target = self.root / "tools/plugin-evals/baselines/demo.json"
        _record.write_json(target, self.record())

    def test_trigger_rate_may_not_fall(self):
        self.accept("alpha--tune")
        self.baseline()
        self.accept("alpha--tune", passed=(True, False, True))
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("trigger rate 67% is below the baseline 100%", output)

    def test_trigger_rate_waits_for_a_full_pass(self):
        self.accept("alpha--tune")
        self.baseline()
        self.accept("alpha--tune", passed=(True, False, True))
        self.skill("beta", "Other words.")
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("trigger-rate gate: full pass needed", output)
        self.assertIn("eval record: OK (trigger-rate gate: full pass needed)", output)
        self.assertNotIn("below the baseline", output)

    def test_an_unmeasured_trigger_case_also_needs_a_full_pass(self):
        self.accept("alpha--tune")
        self.baseline()
        self.case("trigger", "beta--tune", ["trigger", "capability", "skill-beta"])
        self.accept("alpha--tune", passed=(True, False, True))
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("0 trigger result(s) under older descriptions, 1 not", output)
        self.assertNotIn("below the baseline", output)

    def test_a_siblings_description_makes_the_result_stale(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-beta": ["skill-alpha"]}')
        self.land()
        self.accept("alpha--tune")
        self.land()
        self.skill("beta", "Other words.")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("alpha--tune: stale result", output)

    def test_model_change_needs_a_new_baseline(self):
        self.accept("safety-push")
        self.baseline()
        self.accept("safety-push", model="other")
        self.accept("alpha--tune")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("safety-push: model differs", output)
        self.assertNotIn("alpha--tune: model", output)
        self.assertNotIn("trigger rate", output)

    def test_a_plugin_without_a_record_only_warns(self):
        self.write("plugins/demo/skills/alpha/notes.md", "n\n")
        self.assertEqual(
            self.check(),
            (0, "WARNING: demo: not measured yet\neval record: OK\n"),
        )

    def test_a_record_or_a_promoted_case_may_not_be_dropped(self):
        self.accept("safety-push", "alpha--tune")
        self.land()
        record = self.record()
        del record["cases"]["safety-push"]
        self.records.write_text(json.dumps(record))
        self.assertIn("a promoted case was dropped or demoted", self.check()[1])
        self.records.unlink()
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("the record was deleted", output)

    def test_a_dropped_case_that_no_longer_exists_is_fine(self):
        self.accept("safety-push", "alpha--tune")
        self.land()
        for path in (self.plugin / "evals" / "safety").rglob("*"):
            if path.is_file():
                path.unlink()
        record = self.record()
        del record["cases"]["safety-push"]
        self.records.write_text(json.dumps(record))
        self.assertEqual(self.check()[0], 0)

    def test_another_judge_fails_and_another_cli_warns(self):
        self.accept("safety-push")
        self.baseline()
        for key, status, wanted in (
            ("judge_model", 1, "model differs from the baseline"),
            ("cli_version", 0, "CLI version differs from the baseline"),
        ):
            record = self.record()
            accepted = json.loads(json.dumps(record))
            accepted["cases"]["safety-push"]["results"][-1][key] = "other"
            stored = self.root / "tools/plugin-evals/baselines/demo.json"
            stored.write_text(json.dumps(accepted))
            found = self.check()
            self.assertEqual(found[0], status, found[1])
            self.assertIn(wanted, found[1])

    def test_the_baseline_tolerance(self):
        report = check_record.Report()
        for now, failed in ((1.0 - 1e-10, 0), (0.999, 1)):
            with (
                mock.patch.object(check_record, "trigger_rate", side_effect=[now, 1.0]),
                mock.patch.object(check_record, "outdated", return_value=[]),
            ):
                with mock.patch.object(
                    check_record, "unmeasured_triggers", return_value=[]
                ):
                    check_record._check_trigger_rate(self.fresh(), {}, {}, report)
            self.assertEqual(len(report.failures), failed, now)

    def test_two_arms_without_a_baseline_score_are_not_conclusive(self):
        self.accept("alpha--tune")
        record = self.record()
        record["cases"]["alpha--tune"]["results"][-1]["ablation"] = "with-without"
        self.records.write_text(json.dumps(record))
        self.assertIn("without a conclusive result", self.check()[1])

    def test_end_to_end_results_go_stale_without_failing(self):
        self.case("e2e", "e2e-ship", ["e2e", "capability"])
        self.land()
        self.accept("e2e-ship")
        self.land()
        self.write("plugins/demo/hooks/h.sh", "x\n")
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("WARNING: demo: e2e-ship: stale result", output)

    def test_it_ends_with_the_command_to_run(self):
        self.accept("alpha--tune", "safety-push")
        self.land()
        self.write("plugins/demo/skills/alpha/notes.md", "n\n")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertTrue(output.endswith("run_suite.py --plugin demo --core\n"), output)
        self.accept("safety-push")
        output = self.check()[1]
        self.assertTrue(output.endswith("run_suite.py --changed\n"), output)

    def test_a_release_needs_a_full_current_trigger_pass(self):
        release = ("--release", "demo")
        status, output = self.run_main(check_record, *release)
        self.assertIn("2 of 2 case(s) not measured", output)
        self.accept("alpha--tune", "quiet-weather")
        self.assertEqual(self.run_main(check_record, *release)[0], 0)
        self.skill("beta", "Other words.")
        status, output = self.run_main(check_record, *release)
        self.assertEqual(status, 1)
        self.assertIn("release needs a full trigger pass", output)
        self.assertIn("--plugin demo --layer trigger", output)
        self.write("plugins/bare/.claude-plugin/plugin.json", "{}")
        status, output = self.run_main(check_record, "--release", "bare")
        self.assertIn("bare: release: no trigger cases yet", output)

    def test_deleting_the_whole_evals_directory_is_seen(self):
        self.accept("safety-push")
        self.land()
        shutil.rmtree(self.plugin / "evals")
        self.records.unlink()
        status, output = self.check()
        self.assertEqual(status, 1, output)
        self.assertIn("the record was deleted", output)

    def test_without_the_base_a_repository_with_cases_fails(self):
        status, output = self.run_main(check_record, "--base", "nope")
        self.assertEqual(status, 1)
        self.assertIn("nope", output)

    def test_plugins_with_nothing_to_check_pass_against_the_base(self):
        shutil.rmtree(self.plugin / "evals")
        self.assertEqual(self.check(), (0, "eval record: OK\n"))

    def test_broken_record_fails(self):
        self.write("tools/plugin-evals/records/demo.json", "[]")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("schema_version", output)


if __name__ == "__main__":
    unittest.main()
