import json
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _record  # isort: skip
import aggregate  # isort: skip


def entry(*passed, without=None, errors=0, status="capability"):
    attempts = [{"passed": p, "score": float(p), "errors": []} for p in passed]
    attempts += [{"passed": False, "errors": ["timeout"]}] * errors
    result = {
        "hashes": {},
        "attempts": attempts,
        "without_score": without,
        "cost_usd": 0.5,
    }
    return {"status": status, "results": [result]}


class AggregateTest(support.RepoTest):
    def cases(self, **entries):
        names = {"tune": "alpha--tune", "quiet": "quiet-weather", "safe": "safety-push"}
        record = _record.empty_record()
        record["cases"] = {names[k]: v for k, v in entries.items()}
        current = _record.descriptions_hash(_cases.load_plugins(self.root)[0])
        for found in record["cases"].values():
            found["results"][0]["descriptions_hash"] = current
        _record.write(self.records, record)

    def test_summary(self):
        self.cases(
            tune=entry(True, False, True, without=0.0, errors=1),
            quiet=entry(True, True, False),
        )
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(self.records))
        self.assertEqual(summary["not_measured"], ["safety-push"])
        self.assertEqual((summary["pass_at_3"], summary["pass_all_3"]), (1.0, 0.0))
        self.assertAlmostEqual(summary["trigger_rate"], 2 / 3)
        self.assertAlmostEqual(summary["false_trigger_rate"], 1 / 3)
        self.assertAlmostEqual(summary["mean_lift"], 2 / 3)
        self.assertEqual(summary["cost_usd"], 1.0)
        self.assertEqual(summary["rows"][0]["errors"], 1)

    def test_a_usage_limit_run_is_no_error_of_the_case(self):
        found = entry(True, True, errors=1)
        limited = {"passed": False, "errors": ["usage-limit"]}
        found["results"][0]["attempts"].append(limited)
        self.cases(tune=found)
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(self.records))
        self.assertEqual(summary["rows"][0]["errors"], 1)

    def test_no_trigger_rate_under_older_descriptions(self):
        self.cases(tune=entry(True, True, True))
        self.skill("alpha", "Other words.")
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(self.records))
        self.assertIsNone(summary["trigger_rate"])
        self.assertEqual(summary["outdated_triggers"], ["alpha--tune"])
        self.assertIn(
            "older descriptions: 1. Trigger-rate gate: full pass needed.",
            aggregate.render(summary),
        )

    def test_no_trigger_rate_while_a_trigger_case_is_unmeasured(self):
        self.case("trigger", "beta--tune", ["trigger", "capability", "skill-beta"])
        self.cases(tune=entry(True, True, True))
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(self.records))
        self.assertIsNone(summary["trigger_rate"])
        self.assertTrue(summary["full_pass_needed"])

    def test_report_and_json(self):
        self.assertEqual(self.run_main(aggregate), (0, "no records yet\n"))
        self.cases(safe=entry(True, True, True))
        status, output = self.run_main(aggregate)
        self.assertEqual(status, 0)
        self.assertIn("trigger rate -, false triggers -, mean lift -", output)
        self.assertIn(
            "| safety-push | safety | 3/3 | yes | - | - | $0.50 | 0 |", output
        )
        status, output = self.run_main(aggregate, "--json", "--plugin", "demo")
        self.assertEqual(json.loads(output)[0]["plugin"], "demo")

    def test_accept_baseline_copies_the_record_on_main(self):
        passing = entry(True, True, True)
        self.cases(safe=passing, tune=entry(True, True, True))
        self.commit("record")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.cases(safe=entry(False, False, False))
        status, output = self.run_main(
            aggregate, "--accept-baseline", "--plugin", "demo"
        )
        self.assertEqual(status, 0, output)
        path = self.root / "tools/plugin-evals/baselines/demo.json"
        stored = json.loads(path.read_text())
        attempts = stored["cases"]["safety-push"]["results"][0]["attempts"]
        self.assertTrue(attempts[0]["passed"])

    def land(self):
        self.commit("record")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def accept(self):
        return self.run_main(aggregate, "--accept-baseline", "--plugin", "demo")

    def test_refuses_a_bad_baseline_and_keeps_the_old_one(self):
        stored = self.root / "tools/plugin-evals/baselines/demo.json"
        status, output = self.accept()
        self.assertIn("no record on origin/main", output)
        self.cases(tune=entry(True, True, True))
        self.land()
        self.assertEqual(self.accept()[0], 0)
        accepted = stored.read_text()
        for wanted, change in (
            ("not conclusive: safety-push", lambda: self.cases(safe=entry(True))),
            (
                "not measured: alpha--tune",
                lambda: self.cases(safe=entry(True, True, True)),
            ),
            (
                "older descriptions: alpha--tune",
                lambda: (
                    self.cases(tune=entry(True, True, True))
                    or self.skill("alpha", "Other words.")
                ),
            ),
            ("invalid JSON", lambda: self.records.write_text("{")),
        ):
            change()
            self.land()
            status, output = self.accept()
            self.assertEqual(status, 1, output)
            self.assertIn(wanted, output)
            self.assertEqual(stored.read_text(), accepted)
        for argv in (["--accept-baseline"], ["--accept-baseline", "--ref=--all"]):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                aggregate.parse(argv)

    def test_a_ref_that_looks_like_an_option_is_refused(self):
        with self.assertRaisesRegex(_cases.EvalError, "not a git ref"):
            aggregate.accept_baseline(self.root, self.fresh(), "--all")

    def test_the_change_against_the_baseline(self):
        self.cases(tune=entry(True, True, True))
        stored = self.root / "tools/plugin-evals/baselines/demo.json"
        _record.write(stored, _record.load(self.records))
        self.cases(tune=entry(False, True, True), safe=entry(True, True, True))
        status, output = self.run_main(aggregate, "--json")
        self.assertEqual(status, 0, output)
        rows = {r["case"]: r["change"] for r in json.loads(output)[0]["rows"]}
        self.assertAlmostEqual(rows["alpha--tune"], -1 / 3)
        self.assertIsNone(rows["safety-push"])

    def test_no_false_trigger_rate_under_older_descriptions(self):
        self.cases(quiet=entry(True, True, True))
        self.skill("alpha", "Other words.")
        summary = aggregate.summarize(self.fresh(), _record.load(self.records))
        self.assertIsNone(summary["false_trigger_rate"])


if __name__ == "__main__":
    unittest.main()
