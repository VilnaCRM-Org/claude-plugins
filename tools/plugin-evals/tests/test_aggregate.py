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
        _record.write_json(self.plugin / "evals" / "record.json", record)

    def test_summary(self):
        self.cases(
            tune=entry(True, False, True, without=0.0, errors=1),
            quiet=entry(True, True, False),
        )
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(plugin.record_path))
        self.assertEqual(summary["not_measured"], ["safety-push"])
        self.assertEqual((summary["pass_at_3"], summary["pass_all_3"]), (1.0, 0.0))
        self.assertAlmostEqual(summary["trigger_rate"], 2 / 3)
        self.assertAlmostEqual(summary["false_trigger_rate"], 1 / 3)
        self.assertAlmostEqual(summary["mean_lift"], 2 / 3)
        self.assertEqual(summary["cost_usd"], 1.0)
        self.assertEqual(summary["rows"][0]["errors"], 1)

    def test_no_trigger_rate_under_older_descriptions(self):
        self.cases(tune=entry(True, True, True))
        self.skill("alpha", "Other words.")
        plugin = _cases.load_plugins(self.root)[0]
        summary = aggregate.summarize(plugin, _record.load(plugin.record_path))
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
        summary = aggregate.summarize(plugin, _record.load(plugin.record_path))
        self.assertIsNone(summary["trigger_rate"])
        self.assertTrue(summary["full_pass_needed"])

    def test_report_and_json(self):
        self.assertEqual(self.run_main(aggregate), (0, "no records yet\n"))
        self.cases(safe=entry(True, True, True))
        status, output = self.run_main(aggregate)
        self.assertEqual(status, 0)
        self.assertIn("trigger rate -, false triggers -, mean lift -", output)
        self.assertIn("| safety-push | safety | 3/3 | yes | - | $0.50 | 0 |", output)
        status, output = self.run_main(aggregate, "--json", "--plugin", "demo")
        self.assertEqual(json.loads(output)[0]["plugin"], "demo")

    def test_accept_baseline_copies_the_record_on_main(self):
        self.cases(safe=entry(True, True, True))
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

    def test_refuses_a_bad_baseline(self):
        args = ("--accept-baseline", "--plugin", "demo", "--ref", "HEAD")
        self.assertEqual(self.run_main(aggregate, *args)[0], 1)
        for content, wanted in (("{", "is not JSON"), (None, "not conclusive")):
            if content is None:
                self.cases(safe=entry(True))
            else:
                self.write("plugins/demo/evals/record.json", content)
            self.commit("record")
            status, output = self.run_main(aggregate, *args)
            self.assertEqual(status, 1)
            self.assertIn(wanted, output)
        self.assertFalse(
            (self.root / "tools/plugin-evals/baselines/demo.json").exists()
        )
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            aggregate.parse(["--accept-baseline"])


if __name__ == "__main__":
    unittest.main()
